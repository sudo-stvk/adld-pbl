import com.cburch.logisim.circuit.*;
import com.cburch.logisim.comp.Component;
import com.cburch.logisim.file.*;
import com.cburch.logisim.proj.*;
import java.awt.image.BufferedImage;
import java.io.File;
import java.lang.reflect.Field;
import javax.imageio.ImageIO;

/** java VideoDump file.circ cycles out.png [keys] : run the circuit, save the RGB Video contents.
 *  keys: characters typed into the Keyboard, one every 150 cycles. */
public class VideoDump {
  public static void main(String[] a) throws Exception {
    LogisimFile lf = new Loader(null).openLogisimFile(new File(a[0]));
    Project proj = new Project(lf);
    Circuit main = lf.getMainCircuit();
    CircuitState st = proj.getCircuitState(main);
    Propagator prop = st.getPropagator();
    prop.propagate();
    int cycles = Integer.parseInt(a[1]);
    String keys = a.length > 3 ? a[3] : "";
    Component video = null, kbd = null;
    for (Component c : main.getNonWires()) {
      String n = c.getFactory().getName();
      if (n.equals("RGB Video")) video = c;
      if (n.equals("Keyboard")) kbd = c;
    }
    int k = 0;
    for (int i = 0; i < cycles; i++) {
      if (kbd != null && k < keys.length() && i % 150 == 0) {
        com.cburch.logisim.instance.InstanceState is =
            st.getInstanceState(com.cburch.logisim.instance.Instance.getInstanceFor(kbd));
        com.cburch.logisim.std.io.Keyboard.addToBuffer(is, new char[] {keys.charAt(k++)});
      }
      prop.toggleClocks(); prop.propagate();
      prop.toggleClocks(); prop.propagate();
    }
    Object state = st.getData(video);
    Field f = state.getClass().getDeclaredField("img");
    f.setAccessible(true);
    BufferedImage img = (BufferedImage) f.get(state);
    System.out.println("img " + img.getWidth() + "x" + img.getHeight() + " type=" + img.getType() + " cm=" + img.getColorModel());
    System.out.printf("px(5,5)=%08x px(1,16)=%08x px(0,0)=%08x%n", img.getRGB(5,5), img.getRGB(1,16), img.getRGB(0,0));
    BufferedImage big = new BufferedImage(256, 256, BufferedImage.TYPE_INT_RGB);
    for (int y = 0; y < big.getHeight(); y++)
      for (int x = 0; x < big.getWidth(); x++) big.setRGB(x, y, img.getRGB(x / 8, y / 8));
    ImageIO.write(big, "png", new File(a[2]));
    System.out.println("saved " + a[2]);
    System.exit(0);
  }
}
