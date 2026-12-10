import com.cburch.logisim.circuit.*;
import com.cburch.logisim.comp.*;
import com.cburch.logisim.data.Bounds;
import com.cburch.logisim.file.*;
import com.cburch.logisim.proj.*;
import java.awt.*;
import java.awt.image.BufferedImage;
import java.io.File;
import javax.imageio.ImageIO;

/** java Snap file.circ outdir [cycles] : render every circuit sheet to PNG (after running N cycles). */
public class Snap {
  public static void main(String[] a) throws Exception {
    LogisimFile lf = new Loader(null).openLogisimFile(new File(a[0]));
    Project proj = new Project(lf);
    Circuit main = lf.getMainCircuit();
    CircuitState st = proj.getCircuitState(main);
    Propagator prop = st.getPropagator();
    prop.propagate();
    int cycles = a.length > 2 ? Integer.parseInt(a[2]) : 0;
    for (int i = 0; i < cycles; i++) { prop.toggleClocks(); prop.propagate(); prop.toggleClocks(); prop.propagate(); }
    for (Circuit c : lf.getCircuits()) {
      Bounds b = c.getBounds();
      double scale = Math.min(1.0, 4000.0 / Math.max(b.getWidth(), b.getHeight()));
      int w = (int) ((b.getWidth() + 40) * scale), h = (int) ((b.getHeight() + 40) * scale);
      BufferedImage img = new BufferedImage(w, h, BufferedImage.TYPE_INT_RGB);
      Graphics2D g = img.createGraphics();
      g.setRenderingHint(RenderingHints.KEY_ANTIALIASING, RenderingHints.VALUE_ANTIALIAS_ON);
      g.setColor(Color.WHITE);
      g.fillRect(0, 0, w, h);
      g.scale(scale, scale);
      g.translate(-b.getX() + 20, -b.getY() + 20);
      CircuitState cs = c == main ? st : null;
      if (cs == null) cs = proj.getCircuitState(c);
      ComponentDrawContext ctx = new ComponentDrawContext(null, c, cs, g, g);
      c.draw(ctx, java.util.Collections.emptySet());
      ImageIO.write(img, "png", new File(a[1], c.getName() + ".png"));
      System.out.println("saved " + c.getName() + " " + w + "x" + h);
    }
    System.exit(0);
  }
}
