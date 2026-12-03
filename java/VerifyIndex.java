// Independent verification using the standard Java JAR signature API.
import java.io.ByteArrayOutputStream;
import java.io.InputStream;
import java.security.CodeSigner;
import java.security.MessageDigest;
import java.security.Security;
import java.security.cert.Certificate;
import java.security.cert.X509Certificate;
import java.security.interfaces.RSAPublicKey;
import java.util.Arrays;
import java.util.HashSet;
import java.util.HexFormat;
import java.util.Locale;
import java.util.Set;
import java.util.jar.JarEntry;
import java.util.jar.JarFile;
import java.util.stream.Collectors;

public final class VerifyIndex {
    private static final int LIMIT = 128 * 1024 * 1024;

    private static void allowLegacySha1(String property) {
        // Only relax the exact legacy SHA-1 date constraints, in this JVM only.
        // Leave MD5, weak keys, all other algorithms and TLS policy disabled.
        String value = Security.getProperty(property);
        if (value == null) throw new IllegalStateException("Missing algorithm policy");
        String filtered = Arrays.stream(value.split(","))
            .map(String::trim)
            .filter(part -> !part.matches("(?i)SHA1 (?:usage SignedJAR & )?denyAfter [0-9]{4}-[0-9]{2}-[0-9]{2}"))
            .collect(Collectors.joining(", "));
        Security.setProperty(property, filtered);
    }

    private static byte[] verify(String path, String fingerprint, boolean legacy) throws Exception {
        if (!fingerprint.matches("[0-9a-f]{64}")) throw new SecurityException("Invalid pin");
        String payload = legacy ? "index-v1.json" : "entry.json";
        if (legacy) {
            allowLegacySha1("jdk.jar.disabledAlgorithms");
            allowLegacySha1("jdk.certpath.disabledAlgorithms");
        }
        try (JarFile jar = new JarFile(path, true)) {
            Set<String> seen = new HashSet<>();
            Set<String> signatures = new HashSet<>(), blocks = new HashSet<>();
            boolean manifest = false;
            JarEntry data = null;
            var entries = jar.entries();
            while (entries.hasMoreElements()) {
                JarEntry entry = entries.nextElement();
                String name = entry.getName();
                if (!seen.add(name.toUpperCase(Locale.ROOT)) || seen.size() > 8)
                    throw new SecurityException("Duplicate or unexpected JAR entries");
                if (name.equals("META-INF/") && entry.isDirectory()) continue;
                if (entry.isDirectory()) throw new SecurityException("Unexpected directory");
                if (name.equals(payload)) {
                    data = entry;
                } else if (name.equals("META-INF/MANIFEST.MF")) {
                    manifest = true;
                } else if (name.matches("META-INF/[A-Za-z0-9_-]+\\.SF")) {
                    signatures.add(name.substring(0, name.length() - 3));
                } else if (name.matches("META-INF/[A-Za-z0-9_-]+\\.(RSA|DSA|EC)")) {
                    blocks.add(name.substring(0, name.lastIndexOf('.')));
                } else {
                    throw new SecurityException("Unexpected JAR entry");
                }
            }
            if (!manifest || data == null || signatures.size() != 1 || !signatures.equals(blocks))
                throw new SecurityException("Incomplete JAR signature");
            if (data.getSize() < 1 || data.getSize() > LIMIT)
                throw new SecurityException("Invalid index size");
            // Reading the complete entry triggers verification of the signed digest.
            ByteArrayOutputStream output = new ByteArrayOutputStream();
            try (InputStream input = jar.getInputStream(data)) {
                byte[] buffer = new byte[65536];
                int count;
                while ((count = input.read(buffer)) != -1) {
                    if (output.size() > LIMIT - count) throw new SecurityException("Index too large");
                    output.write(buffer, 0, count);
                }
            }
            if (output.size() != data.getSize()) throw new SecurityException("Truncated index");
            CodeSigner[] signers = data.getCodeSigners();
            if (signers == null || signers.length != 1)
                throw new SecurityException("Expected one verified signer");
            Certificate certificate = signers[0].getSignerCertPath().getCertificates().get(0);
            if (!(certificate instanceof X509Certificate))
                throw new SecurityException("Invalid certificate");
            if (!(certificate.getPublicKey() instanceof RSAPublicKey rsa)
                    || rsa.getModulus().bitLength() < 2048)
                throw new SecurityException("Expected RSA repository key of at least 2048 bits");
            byte[] expected = HexFormat.of().parseHex(fingerprint);
            byte[] actual = MessageDigest.getInstance("SHA-256").digest(certificate.getEncoded());
            if (!MessageDigest.isEqual(expected, actual))
                throw new SecurityException("Repository certificate mismatch");
            return output.toByteArray();
        }
    }

    public static void main(String[] args) {
        try {
            if (args.length != 3 || !(args[2].equals("entry") || args[2].equals("v1")))
                throw new IllegalArgumentException("Expected JAR, fingerprint, format");
            byte[] result = verify(args[0], args[1], args[2].equals("v1"));
            System.out.write(result);
            System.out.flush();
            if (System.out.checkError()) throw new IllegalStateException("Output failed");
        } catch (Exception e) {
            System.err.println("Signed index verification failed");
            System.exit(1);
        }
    }
}
