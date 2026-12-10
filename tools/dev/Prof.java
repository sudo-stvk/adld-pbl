import java.util.*;
public class Prof {
  public static void main(String[] a) throws Exception {
    Map<String,Integer> top = new HashMap<>(), any = new HashMap<>();
    int[] n = {0};
    Runtime.getRuntime().addShutdownHook(new Thread(() -> {
      System.err.println("samples " + n[0]);
      top.entrySet().stream().sorted((x,y)->y.getValue()-x.getValue()).limit(25).forEach(e -> System.err.println("TOP " + e.getValue() + " " + e.getKey()));
      any.entrySet().stream().sorted((x,y)->y.getValue()-x.getValue()).limit(60).forEach(e -> System.err.println("ANY " + e.getValue() + " " + e.getKey()));
    }));
    Thread t = new Thread(() -> { try { com.cburch.logisim.Main.main(a); } catch (Exception e) { e.printStackTrace(); } });
    t.setDaemon(false);
    t.start();
    Thread.sleep(3000);
    while (true) {
      for (Map.Entry<Thread, StackTraceElement[]> e : Thread.getAllStackTraces().entrySet()) {
        StackTraceElement[] st = e.getValue();
        if (st.length == 0 || e.getKey() == Thread.currentThread()) continue;
        if (e.getKey().getState() != Thread.State.RUNNABLE) continue;
        if (!st[0].getClassName().startsWith("com.cburch") && !Arrays.stream(st).limit(6).anyMatch(s -> s.getClassName().startsWith("com.cburch"))) continue;
        n[0]++;
        String k = st[0].getClassName() + "." + st[0].getMethodName();
        for (int i = 0; i < Math.min(st.length, 12); i++) if (st[i].getMethodName().equals("propagate") && st[i].getClassName().endsWith("CircuitWires")) { k = "CW:" + st[i].getLineNumber() + " <- " + st[Math.max(0,i-1)].getMethodName() + ":" + st[Math.max(0,i-1)].getLineNumber() + " top=" + st[0].getMethodName(); break; }
        top.merge(k, 1, Integer::sum);
        Set<String> seen = new HashSet<>();
        for (int i = 0; i < Math.min(st.length, 30); i++) {
          String m = st[i].getClassName() + "." + st[i].getMethodName();
          if (m.startsWith("com.cburch") && seen.add(m)) any.merge(m, 1, Integer::sum);
        }
      }
      Thread.sleep(5);
    }
  }
}
