#!/usr/bin/env python3
"""WEB-001B renderer, adapted from the verified OpenCode prototype.
Use only through icon_worker.py, which confines the process before APK parsing.
Supports square VectorDrawable with solid and bounded linear-gradient fills/strokes, groups with uniform
positive scales, clip-path, solid rectangular ShapeDrawable, and Adaptive Icon.
Unsupported features are reported, not approximated silently. Not a complete
Android Resources or Skia implementation.
"""
import ctypes as C
import io
import math
import re
import stat
import struct
import zipfile
from contextlib import contextmanager
from functools import partial

from PIL import Image
from androguard.core.bytecodes.axml import ARSCParser, AXMLPrinter
from fontTools.pens.cairoPen import CairoPen
from fontTools.svgLib.path import parse_path

MIB = 1024 * 1024
SIZE, SS, API = 192, 3, 35
NS = '{http://schemas.android.com/apk/res/android}'
FRAMEWORK = {0x0106000D: '#00000000'}  # android:color/transparent (AOSP public-final.xml)
# Default config_icon_mask from AOSP android-16.0.0_r1; device overlays may differ.
AOSP_MASK = ('M50,0L92,0C96.42,0 100,4.58 100,8L100,92C100,96.42 96.42,100 92,100'
             'L8,100C4.58,100 0,96.42 0,92L0,8C0,4.42 4.42,0 8,0L50,0Z')
REF = re.compile(r'@(?:(android):)?(?:0x)?([0-9a-f]{8})', re.I)
# AAPT2 generates local gradient XML files with names such as $icon__0.xml.
RES_XML = re.compile(r'res/(?:[A-Za-z0-9_][A-Za-z0-9_.+-]*/)*[A-Za-z0-9_$][A-Za-z0-9_.$+-]*\.xml')
NUM = re.compile(r'[+-]?(?:[0-9]+(?:\.[0-9]*)?|\.[0-9]+)(?:[eE][+-]?[0-9]+)?')
PATH_COMMANDS = 'MmZzLlHhVvCcSsQqTtAa'
PATH_TOKEN = re.compile(f'[{PATH_COMMANDS}]|{NUM.pattern}|[ ,\\t\\r\\n]+', re.ASCII)
DEVICE_BOUND = 16384


class Unsupported(ValueError):
    pass


def need(ok, what):
    if not ok:
        raise Unsupported(what)


def chunk(data, typ, header):
    need(len(data) >= header and struct.unpack_from('<HHI', data) == (typ, header, len(data)),
         'invalid binary Android chunk header')
    return data


def decode_axml(data, max_nodes, max_depth):
    parsed = AXMLPrinter(chunk(data, 3, 8))
    need(parsed.is_valid(), 'invalid AXML')
    root = parsed.get_xml_obj()  # typed binary AXML, not parsing untrusted text XML/DTD
    need(root is not None, 'empty AXML')
    work, n = [(root, 0)], 0
    while work:
        x, depth = work.pop()
        n += 1
        need(n <= max_nodes and depth <= max_depth and len(x.attrib) <= 64, 'XML structure limit')
        work.extend((child, depth + 1) for child in x)
    return root


class Resources:
    def __init__(self, path):
        self.zip = zipfile.ZipFile(path)
        self.loaded = 0
        self.xml_cache, self.trace = {}, {}
        self.ref_count = 0
        try:
            entries = self.zip.infolist()
            need(len(entries) <= 12000 and len(self.zip.NameToInfo) == len(entries),
                 'ZIP entry limit or duplicate names')
            manifest = decode_axml(self.read('AndroidManifest.xml', MIB), 4096, 32)
            self.package = manifest.get('package')
            self.version_code = manifest.get(NS + 'versionCode')
            apps = manifest.findall('application')
            need(len(apps) == 1 and self.package, 'invalid manifest application')
            self.application = apps[0]
            self.table = ARSCParser(chunk(self.read('resources.arsc', 12*MIB), 2, 12))
        except BaseException:
            self.zip.close()
            raise

    def read(self, name, cap):
        entry = self.zip.getinfo(name)  # exact name; no extract()/extractall()
        ptype = stat.S_IFMT(entry.external_attr >> 16) if entry.create_system == 3 else 0
        need(0 < entry.file_size <= cap and not entry.flag_bits & 1
             and entry.compress_type in (zipfile.ZIP_STORED, zipfile.ZIP_DEFLATED)
             and ptype in (0, stat.S_IFREG),
             f'unsupported or oversized ZIP entry: {name}')
        self.loaded += entry.file_size
        need(self.loaded <= 20*MIB, 'total decompression limit')
        with self.zip.open(entry) as f:
            data = f.read(cap + 1)
        need(len(data) == entry.file_size, 'ZIP entry size mismatch')
        return data

    def value(self, spec, seen=()):
        need(len(seen) < 12 and isinstance(spec, str), 'resource reference limit')
        if spec.startswith('#'):
            return spec
        match = REF.fullmatch(spec)
        need(match is not None, 'unsupported resource reference (theme, name or external package)')
        return self.by_id(int(match[2], 16), bool(match[1]), seen)

    def by_id(self, rid, framework, seen):
        self.ref_count += 1
        need(self.ref_count <= 128 and len(seen) < 12 and rid not in seen,
             'resource cycle or reference limit')
        if framework or rid >> 24 == 1:
            need(rid in FRAMEWORK, f'unsupported framework resource 0x{rid:08x}')
            self.trace[f'android:{rid:08x}'] = FRAMEWORK[rid]
            return FRAMEWORK[rid]
        res = self.table.get_id(self.package, rid)
        need(res is not None, f'resource not in APK package: 0x{rid:08x}')
        candidates = []
        variants = self.table.get_res_configs(rid)
        need(len(variants) <= 128, 'resource config limit')
        for cfg, entry in variants:
            q = cfg.get_qualifier()
            neutral = re.fullmatch(r'(anydpi)?(?:-?v([0-9]{1,3}))?', q)
            sdk = cfg.version & 0xFFFF
            if neutral and sdk <= API and (cfg.version >> 16) == 0:
                candidates.append(((bool(neutral[1]), sdk), q, entry))
        need(bool(candidates), f'no neutral vector configuration for {res[1]}')
        _, qualifier, item = max(candidates, key=lambda row: row[0])
        need(not item.is_complex(), 'complex resource not supported')
        v = item.key
        typ = v.get_data_type()
        if typ == 1:  # follow typed resource references ourselves; do not recurse via Androguard
            result = self.by_id(v.get_data(), False, (*seen, rid))
        else:
            need(typ == 3 or 28 <= typ <= 31, f'unsupported resource type {typ}')
            result = v.format_value()
        self.trace[f'{rid:08x}'] = {'name': f'{res[0]}/{res[1]}', 'qualifier': qualifier, 'value': result}
        return result

    def drawable(self, ref):
        value = self.value(ref)
        if value.startswith('#'):
            return value
        return self.xml(value)

    def xml(self, value):
        need(RES_XML.fullmatch(value) is not None, 'expected a local XML drawable')
        if value not in self.xml_cache:
            need(len(self.xml_cache) < 24, 'drawable count limit')
            self.xml_cache[value] = decode_axml(self.read(value, 256*1024), 256, 12)
        return self.xml_cache[value]


def attrs(node, allowed):
    values = {}
    for key, value in node.attrib.items():
        need(key.startswith(NS) and key[len(NS):] in allowed, f'unsupported {node.tag} attribute: {key}')
        values[key[len(NS):]] = value
    return values


def number(s, bound=8192):
    need(isinstance(s, str) and len(s) <= 32 and NUM.fullmatch(s), 'invalid number')
    n = float(s)
    need(math.isfinite(n) and abs(n) <= bound, 'numeric bound')
    return n


def scalar(a, k, default, lo, hi):
    value = number(a.get(k, str(default)))
    need(lo <= value <= hi, f'{k} outside supported range')
    return value


def rgba(spec):
    need(re.fullmatch(r'#[0-9A-Fa-f]{6}(?:[0-9A-Fa-f]{2})?', spec) is not None, 'nonliteral ARGB color')
    n = bytes.fromhex(spec[1:]); channels = n if len(n) == 4 else bytes([255]) + n
    a, r, g, b = [v / 255.0 for v in channels]
    return r, g, b, a


D, I, P = C.c_double, C.c_int, C.c_void_p
WRITE = C.CFUNCTYPE(I, P, P, C.c_uint)
lib = C.CDLL('libcairo.so.2')


def bind(name, result, *args):
    f = getattr(lib, 'cairo_' + name)
    f.restype, f.argtypes = result, args
    return f


create_image = bind('image_surface_create', P, I, I, I)
create = bind('create', P, P)
destroy = bind('destroy', None, P)
destroy_surface = bind('surface_destroy', None, P)
surface_status = bind('surface_status', I, P)
write_png = bind('surface_write_to_png_stream', I, P, WRITE, P)
linear_pattern = bind('pattern_create_linear', P, D, D, D, D)
pattern_status = bind('pattern_status', I, P)
pattern_destroy = bind('pattern_destroy', None, P)
pattern_add_stop = bind('pattern_add_color_stop_rgba', None, P, D, D, D, D, D)
pattern_extend = bind('pattern_set_extend', None, P, I)
set_source_pattern = bind('set_source', None, P, P)
ops = {}
for name, signature in {
    'save': (), 'restore': (), 'new_path': (), 'close_path': (), 'clip': (), 'fill': (),
    'fill_preserve': (), 'stroke': (), 'paint_with_alpha': (D,), 'push_group': (),
    'pop_group_to_source': (), 'translate': (D,D), 'scale': (D,D), 'rotate': (D,),
    'rectangle': (D,D,D,D), 'arc': (D,D,D,D,D), 'move_to': (D,D), 'line_to': (D,D),
    'curve_to': (D,D,D,D,D,D), 'set_source_rgba': (D,D,D,D), 'set_antialias': (I,),
    'set_fill_rule': (I,), 'set_line_width': (D,), 'set_miter_limit': (D,),
    'set_line_cap': (I,), 'set_line_join': (I,), 'status': (),
    'user_to_device': (C.POINTER(D), C.POINTER(D)),
    'user_to_device_distance': (C.POINTER(D), C.POINTER(D)),
}.items():
    ops[name] = bind(name, I if name == 'status' else None, P, *signature)


class Canvas:
    def __init__(self):
        self.tokens = 0

    def __enter__(self):
        self.surface = create_image(0, SIZE * SS, SIZE * SS)  # CAIRO_FORMAT_ARGB32
        self.ctx = create(self.surface)
        if surface_status(self.surface) or self.status():
            self.__exit__()
            raise Unsupported('Cairo allocation failed')
        self.scale(SS, SS)
        self.set_antialias(6)  # CAIRO_ANTIALIAS_BEST
        return self

    def __exit__(self, *_):
        destroy(self.ctx)
        destroy_surface(self.surface)

    def __getattr__(self, name):
        if name in ops:
            return partial(ops[name], self.ctx)
        raise AttributeError(name)

    @contextmanager
    def saved(self):
        self.save()
        try:
            yield
        finally:
            self.restore()

    def _checked_draw(self, op, *xy):
        for x, y in zip(xy[::2], xy[1::2]):
            xx, yy = D(x), D(y)
            ops['user_to_device'](self.ctx, C.byref(xx), C.byref(yy))
            need(abs(xx.value) <= DEVICE_BOUND and abs(yy.value) <= DEVICE_BOUND,
                 'transformed coordinate limit')
        ops[op](self.ctx, *xy)

    def move_to(self, *xy):
        self._checked_draw('move_to', *xy)

    def line_to(self, *xy):
        self._checked_draw('line_to', *xy)

    def curve_to(self, *xy):
        self._checked_draw('curve_to', *xy)

    def set_line_width(self, w):
        x,y = D(w), D(0)
        ops['user_to_device_distance'](self.ctx, C.byref(x), C.byref(y))
        need(math.hypot(x.value, y.value) <= 4096, 'transformed stroke width limit')
        ops['set_line_width'](self.ctx, w)

    def path(self, data):
        need(0 < len(data) <= 16384 and data.lstrip().startswith(('M','m')), 'invalid or long pathData')
        pos = 0
        while pos < len(data):
            token = PATH_TOKEN.match(data, pos)
            need(token is not None, 'invalid pathData token')
            pos = token.end()
            t = token[0]
            if t[0] not in ' ,\t\r\n':
                self.tokens += 1
                need(self.tokens <= 20000, 'path complexity limit')
                if t not in PATH_COMMANDS:
                    number(t)
        self.new_path()
        parse_path(data, CairoPen(None, self))
        need(self.status() == 0, 'Cairo path error')

    def pixels(self):
        imdata = bytearray()

        @WRITE
        def sink(_closure, ptr, length):
            if len(imdata) + length > 4*MIB:
                return 11  # CAIRO_STATUS_WRITE_ERROR
            imdata.extend(C.string_at(ptr, length))
            return 0

        need(not self.status() and not write_png(self.surface, sink, None), 'Cairo PNG output error')
        with Image.open(io.BytesIO(imdata)) as image:
            need(image.size == (SIZE * SS, SIZE * SS), 'unexpected Cairo output dimensions')
            return image.convert('RGBA').resize((SIZE,SIZE), Image.Resampling.LANCZOS).tobytes()


def set_color(c, res, spec, opacity=1):
    value = res.value(spec)
    if value.startswith('#'):
        r,g,b,a = rgba(value)
        c.set_source_rgba(r,g,b,a*opacity)
        return
    # Android compiled VectorDrawable fillColor can reference an XML gradient.
    # Do not interpret arbitrary color state lists, themes or nested drawables.
    node = res.xml(value)
    need(node.tag == 'gradient', 'unsupported complex color')
    a = attrs(node, {'type','startX','startY','endX','endY','tileMode',
                     'startColor','centerColor','endColor'})
    need(a.get('type','0') in ('0','linear') and a.get('tileMode','0') in ('0','clamp'),
         'only clamped linear gradients are supported')
    coords = tuple(scalar(a,k,0,-8192,8192) for k in ('startX','startY','endX','endY'))
    need(coords[:2] != coords[2:], 'degenerate linear gradient')
    for x,y in (coords[:2],coords[2:]):
        xx,yy = D(x),D(y)
        ops['user_to_device'](c.ctx,C.byref(xx),C.byref(yy))
        need(abs(xx.value) <= DEVICE_BOUND and abs(yy.value) <= DEVICE_BOUND,
             'transformed gradient coordinate limit')
    stops = []
    if len(node):
        need(2 <= len(node) <= 32, 'gradient stop count limit')
        for child in node:
            need(child.tag == 'item' and len(child) == 0, 'unsupported gradient item')
            item = attrs(child, {'color','offset'})
            need(set(item) == {'color','offset'}, 'missing gradient item attributes')
            offset = scalar(item,'offset',0,0,1)
            need(not stops or offset >= stops[-1][0], 'unordered gradient stops')
            stops.append((offset,rgba(res.value(item['color']))))
    else:
        need('startColor' in a and 'endColor' in a, 'missing gradient colors')
        stops = [(0,rgba(res.value(a['startColor'])))]
        if 'centerColor' in a:
            stops.append((0.5,rgba(res.value(a['centerColor']))))
        stops.append((1,rgba(res.value(a['endColor']))))
    pattern = linear_pattern(*coords)
    need(pattern, 'Cairo gradient allocation failed')
    try:
        need(not pattern_status(pattern), 'Cairo gradient error')
        pattern_extend(pattern,3)  # CAIRO_EXTEND_PAD / Android CLAMP
        for offset,(r,g,b,alpha) in stops:
            pattern_add_stop(pattern,offset,r,g,b,alpha*opacity)
        need(not pattern_status(pattern), 'Cairo gradient stop error')
        set_source_pattern(c.ctx,pattern)
        need(not c.status(), 'Cairo gradient source error')
    finally:
        pattern_destroy(pattern)


def label_enum(spec, mapping):
    need(spec in mapping, f'unsupported enum: {spec}')
    return mapping[spec]


def draw_nodes(c, res, root, group_scale=1, depth=0):
    need(depth <= 8, 'group depth limit')
    for x in root:
        if x.tag == 'group':
            a = attrs(x, {'pivotX','pivotY','translateX','translateY','scaleX','scaleY','rotation'})
            sx, sy = [scalar(a,k,1,0.125,8) for k in ('scaleX','scaleY')]
            need(sx == sy and 0.015625 <= group_scale*sx <= 64, 'unsupported group scale')
            px, py, tx, ty = [scalar(a,k,0,-1024,1024) for k in ('pivotX','pivotY','translateX','translateY')]
            with c.saved():
                c.translate(tx+px,ty+py); c.rotate(math.radians(scalar(a,'rotation',0,-3600,3600)))
                c.scale(sx,sy); c.translate(-px,-py)
                draw_nodes(c,res,x,group_scale*sx,depth+1)
            continue
        need(x.tag in ('path','clip-path') and len(x) == 0, f'unsupported vector element: {x.tag}')
        keys = {'pathData','fillType'}
        if x.tag == 'path':
            keys |= {'fillColor','fillAlpha','strokeColor','strokeAlpha','strokeWidth',
                     'strokeLineCap','strokeLineJoin','strokeMiterLimit'}
        a = attrs(x,keys)
        c.path(a['pathData'])
        c.set_fill_rule(label_enum(a.get('fillType','0'),{'0':0,'nonZero':0,'1':1,'evenOdd':1}))
        if x.tag == 'clip-path':
            c.clip()
            continue
        stroke = scalar(a,'strokeWidth',0,0,512)
        if 'fillColor' in a:
            set_color(c,res,a['fillColor'],scalar(a,'fillAlpha',1,0,1)); c.fill_preserve()
        if stroke and 'strokeColor' in a:
            set_color(c,res,a['strokeColor'],scalar(a,'strokeAlpha',1,0,1))
            c.set_line_width(stroke)
            c.set_line_cap(label_enum(a.get('strokeLineCap','0'),{'0':0,'butt':0,'1':1,'round':1,'2':2,'square':2}))
            c.set_line_join(label_enum(a.get('strokeLineJoin','0'),{'0':0,'miter':0,'1':1,'round':1,'2':2,'bevel':2}))
            c.set_miter_limit(scalar(a,'strokeMiterLimit',4,1,64)); c.stroke()
        c.new_path()


def draw(c, res, drawable, bounds):
    if isinstance(drawable,str):
        c.new_path(); c.rectangle(*bounds); set_color(c,res,drawable); c.fill(); return
    if drawable.tag == 'shape':
        a = attrs(drawable,{'shape'})
        need(a.get('shape','0') in ('0','rectangle') and len(drawable)==1 and drawable[0].tag=='solid'
             and len(drawable[0])==0, 'only a solid rectangular ShapeDrawable is supported')
        draw(c,res,res.value(attrs(drawable[0],{'color'})['color']),bounds); return
    need(drawable.tag=='vector','unsupported drawable type')
    a = attrs(drawable,{'width','height','viewportWidth','viewportHeight','alpha'})
    vw = scalar(a,'viewportWidth',0,1,4096); vh = scalar(a,'viewportHeight',0,1,4096)
    need(vw==vh,'only square vector viewports are supported')
    x,y,w,h = bounds
    with c.saved():
        c.translate(x,y); c.scale(w/vw,h/vh)
        alpha = scalar(a,'alpha',1,0,1)
        if alpha != 1: c.push_group()
        draw_nodes(c,res,drawable)
        if alpha != 1: c.pop_group_to_source(); c.paint_with_alpha(alpha)


def draw_icon(c,res,drawable,layer,mask):
    square = (0,0,SIZE,SIZE)
    if isinstance(drawable,str) or drawable.tag != 'adaptive-icon':
        need(layer=='icon','not an adaptive icon'); draw(c,res,drawable,square); return
    attrs(drawable,set())
    layers = {}
    for node in drawable:
        name = node.tag
        need(name in {'background','foreground','monochrome'} and name not in layers and len(node)==0,
             'unsupported adaptive-icon layer')
        layers[name] = attrs(node,{'drawable'})['drawable']
    need({'background','foreground'} <= layers.keys(),'adaptive-icon layers missing')
    if layer != 'icon':
        need(layer in layers,'requested layer missing'); draw(c,res,res.drawable(layers[layer]),square); return
    # Android expands each layer to 150% of the final bounds. Combine first, mask once.
    c.push_group()
    for name in ('background','foreground'):
        draw(c,res,res.drawable(layers[name]),(-SIZE/4,-SIZE/4,SIZE*1.5,SIZE*1.5))
    c.pop_group_to_source()
    c.new_path(); c.set_fill_rule(0)
    if mask == 'none': c.rectangle(*square)
    elif mask == 'circle': c.arc(SIZE/2,SIZE/2,SIZE/2,0,2*math.pi)
    else:
        with c.saved():
            c.scale(SIZE/100,SIZE/100); c.path(AOSP_MASK)
    c.fill()
