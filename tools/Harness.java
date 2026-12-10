import com.cburch.logisim.circuit.*;
import com.cburch.logisim.file.*;
import com.cburch.logisim.proj.*;
import java.io.File;
import java.lang.reflect.Field;

/** java Harness file.circ cycles  -> depth (propagation time units) per clock edge and speed */
public class Harness {
  public static void main(String[] a) throws Exception {
    Loader loader = new Loader(null);
    LogisimFile lf = loader.openLogisimFile(new File(a[0]));
    Project proj = new Project(lf);
    Circuit main = lf.getMainCircuit();
    CircuitState st = proj.getCircuitState(main);
    Propagator prop = st.getPropagator();
    Field clk = Propagator.class.getDeclaredField("clock");
    clk.setAccessible(true);
    prop.propagate();
    int cycles = Integer.parseInt(a[1]);
    long t0 = System.nanoTime();
    long depthRise = 0, depthFall = 0;
    for (int i = 0; i < cycles; i++) {
      for (int h = 0; h < 2; h++) {
        int c0 = (int) clk.get(prop);
        prop.toggleClocks();
        prop.propagate();
        int d = (int) clk.get(prop) - c0;
        if (h == 0) depthRise += d; else depthFall += d;
      }
    }
    double ms = (System.nanoTime() - t0) / 1e6;
    System.out.printf("cycles=%d  time=%.0f ms  => %.0f Hz   avg depth/edge: %.1f + %.1f%n", cycles, ms,
        cycles / (ms / 1000), depthRise / (double) cycles, depthFall / (double) cycles);
    System.exit(0);
  }
}
