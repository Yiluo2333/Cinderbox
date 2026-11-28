import in.dragonbra.javasteam.util.crypto.CryptoHelper;
import in.dragonbra.javasteam.util.crypto.CryptoException;
import java.nio.charset.StandardCharsets;
import java.security.KeyPair;
import java.security.KeyPairGenerator;
import java.security.Security;
import java.util.Arrays;
import javax.crypto.Cipher;

/** Exercises the real reflective Android provider path; does not contact Steam. */
final class JavaCryptoRuntimeSmoke {
    public static void main(String[] arguments) throws Exception {
        System.setProperty("os.name", "Linux");
        System.setProperty("java.runtime.name", "Android Runtime");
        if (!"SC".equals(CryptoHelper.SEC_PROV)) throw new AssertionError("Android branch not selected");
        if (Security.getProvider("SC") == null || !Security.getProvider("SC").getClass().getName()
                .equals("org.spongycastle.jce.provider.BouncyCastleProvider"))
            throw new AssertionError("SpongyCastle provider not registered");
        byte[] bytes = "Steam encrypted transport smoke test".getBytes(StandardCharsets.UTF_8);
        byte[] key = new byte[32];
        byte[] iv = new byte[16];
        byte[] secret = new byte[16];
        Arrays.fill(key, (byte) 0x41);
        Arrays.fill(iv, (byte) 0x52);
        Arrays.fill(secret, (byte) 0x63);
        byte[] encrypted = CryptoHelper.symmetricEncryptWithIV(bytes, key, iv);
        if (!Arrays.equals(CryptoHelper.symmetricDecrypt(encrypted, key), bytes))
            throw new AssertionError("AES transport round trip failed");
        byte[] authenticated = CryptoHelper.symmetricEncryptWithHMACIV(bytes, key, secret);
        if (!Arrays.equals(CryptoHelper.symmetricDecryptHMACIV(authenticated, key, secret), bytes))
            throw new AssertionError("HMAC transport round trip failed");
        authenticated[authenticated.length - 1] ^= 1;
        boolean rejected = false;
        try { CryptoHelper.symmetricDecryptHMACIV(authenticated, key, secret); }
        catch (CryptoException expected) { rejected = true; }
        if (!rejected) throw new AssertionError("Tampered transport packet accepted");
        if (CryptoHelper.shaHash(bytes).length != 20) throw new AssertionError("SHA1 unavailable");
        KeyPairGenerator generator = KeyPairGenerator.getInstance("RSA", "SC");
        generator.initialize(2048);
        KeyPair rsa = generator.generateKeyPair();
        Cipher cipher = Cipher.getInstance("RSA/ECB/OAEPWithSHA-1AndMGF1Padding", "SC");
        cipher.init(Cipher.ENCRYPT_MODE, rsa.getPublic());
        byte[] envelope = cipher.doFinal(bytes);
        cipher.init(Cipher.DECRYPT_MODE, rsa.getPrivate());
        if (!Arrays.equals(cipher.doFinal(envelope), bytes)) throw new AssertionError("RSA OAEP failed");
        System.out.println("CRYPTO_RUNTIME_OK provider=SC aes=true hmac=true tamper_rejected=true rsa_oaep=true");
    }
}
