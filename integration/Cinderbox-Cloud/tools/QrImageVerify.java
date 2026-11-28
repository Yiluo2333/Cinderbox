import java.awt.image.BufferedImage;
import java.net.URI;
import java.nio.file.Path;
import javax.imageio.ImageIO;
import com.google.zxing.BinaryBitmap;
import com.google.zxing.RGBLuminanceSource;
import com.google.zxing.common.HybridBinarizer;
import com.google.zxing.qrcode.QRCodeReader;

/** Decodes a captured QR bitmap without printing the authentication URL or payload. */
public final class QrImageVerify {
    public static void main(String[] args) throws Exception {
        BufferedImage image = ImageIO.read(Path.of(args[0]).toFile());
        int x = Integer.parseInt(args[1]), y = Integer.parseInt(args[2]);
        int width = Integer.parseInt(args[3]) - x, height = Integer.parseInt(args[4]) - y;
        int[] pixels = image.getRGB(x, y, width, height, null, 0, width);
        String payload = new QRCodeReader().decode(new BinaryBitmap(new HybridBinarizer(
            new RGBLuminanceSource(width, height, pixels)))).getText();
        URI uri = URI.create(payload);
        if (!"https".equals(uri.getScheme()) || !"s.team".equals(uri.getHost()))
            throw new AssertionError("Unexpected Steam QR origin; payload withheld");
        System.out.println("QR_SCREEN_DECODED=true format=QR_CODE origin=https://s.team payload_withheld=true");
    }
}
