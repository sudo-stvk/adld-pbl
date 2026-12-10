import com.cburch.logisim.circuit.*;
import com.cburch.logisim.comp.*;
import com.cburch.logisim.data.*;
import com.cburch.logisim.file.*;
import java.io.File;

/** java SubProbe file.circ CircuitName  -> JSON of instance ends (pin label tips) */
public class SubProbe {
  static String esc(String s) { return s.replace("\\", "\\\\").replace("\"", "\\\""); }

  public static void main(String[] a) throws Exception {
    Loader loader = new Loader(null);
    LogisimFile lf = loader.openLogisimFile(new File(a[0]));
    Circuit circ = lf.getCircuit(a[1]);
    SubcircuitFactory f = circ.getSubcircuitFactory();
    AttributeSet as = f.createAttributeSet();
    Component c = f.createComponent(Location.create(0, 0), as);
    StringBuilder sb = new StringBuilder("{\"ends\":[");
    boolean first = true;
    for (EndData e : c.getEnds()) {
      if (!first) sb.append(',');
      first = false;
      Location L = e.getLocation();
      sb.append('[').append(L.getX()).append(',').append(L.getY()).append(',')
        .append(e.getWidth().getWidth()).append(',').append(e.getType()).append(']');
    }
    sb.append("],\"tips\":[");
    com.cburch.logisim.instance.Instance inst = com.cburch.logisim.instance.Instance.getInstanceFor(c);
    first = true;
    for (com.cburch.logisim.instance.Port pt : inst.getPorts()) {
      if (!first) sb.append(',');
      first = false;
      String tip = pt.getToolTip() == null ? "" : pt.getToolTip().toString();
      sb.append('"').append(esc(tip)).append('"');
    }
    Bounds b = c.getBounds();
    sb.append("],\"bounds\":[").append(b.getX()).append(',').append(b.getY()).append(',')
      .append(b.getWidth()).append(',').append(b.getHeight()).append("]}");
    System.out.println(sb);
    System.exit(0);
  }
}
