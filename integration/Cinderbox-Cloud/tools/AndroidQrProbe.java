import android.graphics.Bitmap;

/** Reproduces the old reflection error, then checks the fixed renderer on a synthetic URL. */
public final class AndroidQrProbe {
    @SuppressWarnings({"unchecked", "rawtypes"})
    public static void main(String[] args) {
        try {
            Class<?> format = Class.forName("com.google.zxing.BarcodeFormat");
            Object qr = Enum.valueOf((Class) format, "QR_CODE");
            Object writer = Class.forName("com.google.zxing.qrcode.QRCodeWriter").getConstructor().newInstance();
            try {
                writer.getClass().getMethod("encode", String.class, format, int.class, int.class)
                    .invoke(writer, "https://s.team/q/1/1", 320, 320);
                throw new AssertionError("Original missing-format call unexpectedly succeeded");
            } catch (IllegalArgumentException expected) {
                System.out.println("QR_OLD_ARGUMENT_BUG_REPRODUCED=true");
            }
            String synthetic = "https://s.team/q/1/1";
            com.google.zxing.common.BitMatrix matrix = new com.google.zxing.qrcode.QRCodeWriter()
                .encode(synthetic, com.google.zxing.BarcodeFormat.QR_CODE, 320, 320);
            int[] pixels = new int[320 * 320];
            for (int y = 0; y < 320; y++) for (int x = 0; x < 320; x++)
                pixels[y * 320 + x] = matrix.get(x, y) ? 0xff000000 : 0xffffffff;
            Bitmap bitmap = Bitmap.createBitmap(pixels, 320, 320, Bitmap.Config.ARGB_8888);
            String decoded = new com.google.zxing.qrcode.QRCodeReader().decode(new com.google.zxing.BinaryBitmap(
                new com.google.zxing.common.HybridBinarizer(new com.google.zxing.RGBLuminanceSource(320, 320, pixels)))).getText();
            if (!synthetic.equals(decoded)) throw new AssertionError("QR roundtrip mismatch");
            System.out.println("QR_RENDER_OK synthetic=true decoded=true width=" + bitmap.getWidth());
        } catch (Throwable failure) {
            failure.printStackTrace(System.out);
            System.exit(1);
        }
    }
}
