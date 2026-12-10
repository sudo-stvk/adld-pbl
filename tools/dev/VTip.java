import com.cburch.logisim.comp.*;
import com.cburch.logisim.data.*;
import com.cburch.logisim.tools.*;
public class VTip {
  public static void main(String[] a) throws Exception {
    Library l = (Library) Class.forName("com.cburch.logisim.std.io.IoLibrary").getDeclaredConstructor().newInstance();
    ComponentFactory f = ((AddTool) l.getTool("RGB Video")).getFactory();
    Component c = f.createComponent(Location.create(100, 300), f.createAttributeSet());
    ToolTipMaker t = (ToolTipMaker) c.getFeature(ToolTipMaker.class);
    for (EndData e : c.getEnds()) {
      Location L = e.getLocation();
      var ev = new ComponentUserEvent(null, L.getX(), L.getY());
      System.out.println((L.getX()-100) + "," + (L.getY()-300) + " -> " + t.getToolTip(ev));
    }
    System.exit(0);
  }
}
