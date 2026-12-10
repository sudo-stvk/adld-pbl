import com.cburch.logisim.comp.*;
import com.cburch.logisim.data.*;
import com.cburch.logisim.tools.*;
import java.io.*;
import java.util.*;

/**
 * Asks Logisim itself where each component's pins are.
 * stdin lines:  LIB|Tool Name|attr=val;attr=val
 *   LIB = Gates, Plexers, Arithmetic, Memory, IO, Wiring
 * Output (one line each): JSON {"ends":[[dx,dy,width,type],...],"bounds":[x,y,w,h],"attrs":{...}}
 */
public class Probe {
  static Map<String, Library> libs = new HashMap<>();

  static Library lib(String n) throws Exception {
    if (libs.containsKey(n)) return libs.get(n);
    String cls = switch (n) {
      case "Gates" -> "com.cburch.logisim.std.gates.GatesLibrary";
      case "Plexers" -> "com.cburch.logisim.std.plexers.PlexersLibrary";
      case "Arithmetic" -> "com.cburch.logisim.std.arith.ArithmeticLibrary";
      case "Memory" -> "com.cburch.logisim.std.memory.MemoryLibrary";
      case "IO" -> "com.cburch.logisim.std.io.IoLibrary";
      case "Wiring" -> "com.cburch.logisim.std.wiring.WiringLibrary";
      default -> throw new IllegalArgumentException(n);
    };
    Library l = (Library) Class.forName(cls).getDeclaredConstructor().newInstance();
    libs.put(n, l);
    return l;
  }

  static String esc(String s) { return s.replace("\\", "\\\\").replace("\"", "\\\""); }

  public static void main(String[] a) throws Exception {
    BufferedReader in = new BufferedReader(new InputStreamReader(System.in));
    String line;
    while ((line = in.readLine()) != null) {
      line = line.strip();
      if (line.isEmpty()) continue;
      try {
        String[] p = line.split("\\|", -1);
        Library l = lib(p[0]);
        Tool t = l.getTool(p[1]);
        if (t == null) {
          StringBuilder names = new StringBuilder();
          for (Tool x : l.getTools()) names.append(x.getName()).append(", ");
          System.out.println("{\"error\":\"no tool " + esc(p[1]) + "; have: " + esc(names.toString()) + "\"}");
          continue;
        }
        ComponentFactory f = ((AddTool) t).getFactory();
        AttributeSet as = f.createAttributeSet();
        if (p.length > 2 && !p[2].isEmpty()) {
          java.util.List<String> pending = new java.util.ArrayList<>(java.util.Arrays.asList(p[2].split(";")));
          for (int pass = 0; pass < 4 && !pending.isEmpty(); pass++) {
            java.util.List<String> later = new java.util.ArrayList<>();
            for (String kv : pending) {
              int i = kv.indexOf('=');
              String k = kv.substring(0, i), v = kv.substring(i + 1);
              Attribute<Object> attr = null;
              for (Attribute<?> x : as.getAttributes()) if (x.getName().equals(k)) attr = (Attribute<Object>) x;
              if (attr == null) { later.add(kv); continue; }
              as.setValue(attr, attr.parse(v));
            }
            pending = later;
          }
          if (!pending.isEmpty()) throw new RuntimeException("no attr " + pending);
        }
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
        if (f instanceof com.cburch.logisim.instance.InstanceFactory inf) {
          boolean ff = true;
          com.cburch.logisim.instance.Instance inst = com.cburch.logisim.instance.Instance.getInstanceFor(c);
          for (com.cburch.logisim.instance.Port pt : inst.getPorts()) {
            if (!ff) sb.append(',');
            ff = false;
            String tip = pt.getToolTip() == null ? "" : pt.getToolTip().toString();
            sb.append('"').append(esc(tip)).append('"');
          }
        }
        Bounds b = c.getBounds();
        sb.append("],\"bounds\":[").append(b.getX()).append(',').append(b.getY()).append(',')
          .append(b.getWidth()).append(',').append(b.getHeight()).append("],\"attrs\":{");
        first = true;
        for (Attribute<?> x : as.getAttributes()) {
          if (x.getName().equals("contents")) continue;
          if (!first) sb.append(',');
          first = false;
          Object v = as.getValue(x);
          String vs = v == null ? "null" : ((Attribute<Object>) x).toStandardString(v);
          String opts = "";
          try {
            java.lang.reflect.Method m = x.getClass().getMethod("getOptions"); m.setAccessible(true);
            Object[] os = (Object[]) m.invoke(x);
            StringBuilder ob = new StringBuilder();
            for (Object o : os) ob.append(((Attribute<Object>) x).toStandardString(o)).append('/');
            opts = " {" + ob + "}";
          } catch (Throwable ig) {}
          sb.append('"').append(esc(x.getName())).append("\":\"").append(esc(vs + opts)).append('"');
        }
        sb.append("}}");
        System.out.println(sb); System.out.flush();
      } catch (Throwable ex) {
        System.out.println("{\"error\":\"" + esc(String.valueOf(ex)) + "\"}"); System.out.flush();
      }
    }
  }
}
