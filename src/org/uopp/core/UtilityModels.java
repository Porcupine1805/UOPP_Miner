package org.uopp.core;

import java.util.Arrays;
import java.util.Random;

public final class UtilityModels {
    private UtilityModels() {}

    public static double[] constant(double[] x) {
        double[] u = new double[x.length];
        Arrays.fill(u, 1.0);
        return u;
    }

    public static double[] deltaRisk(double[] x) {
        double[] raw = new double[x.length];
        raw[0] = 0.1;
        for (int i = 1; i < x.length; i++) raw[i] = 0.1 + Math.abs(x[i] - x[i - 1]);
        return normalizeMeanOne(raw);
    }

    public static double[] robustMagnitude(double[] x) {
        double[] sorted = Arrays.copyOf(x, x.length);
        Arrays.sort(sorted);
        double med = medianSorted(sorted);
        double[] dev = new double[x.length];
        for (int i = 0; i < x.length; i++) dev[i] = Math.abs(x[i] - med);
        double[] dsorted = Arrays.copyOf(dev, dev.length);
        Arrays.sort(dsorted);
        double mad = medianSorted(dsorted);
        if (mad < 1e-12) mad = 1.0;
        double[] raw = new double[x.length];
        for (int i = 0; i < x.length; i++) raw[i] = 0.1 + dev[i] / mad;
        return normalizeMeanOne(raw);
    }

    /** Reproducible positive, skewed utilities; rho blends utility with normalized local-change risk. */
    public static double[] synthetic(double[] x, long seed, double sigma, double rho) {
        if (!Double.isFinite(rho) || rho < 0 || rho > 1 || !Double.isFinite(sigma) || sigma < 0)
            throw new IllegalArgumentException("rho must be finite in [0,1]; sigma must be finite and nonnegative");
        Random rnd = new Random(seed);
        double[] indep = new double[x.length];
        for (int i = 0; i < x.length; i++) indep[i] = Math.exp(sigma * rnd.nextGaussian());
        indep = normalizeMeanOne(indep);
        double[] risk = deltaRisk(x);
        double[] u = new double[x.length];
        for (int i = 0; i < x.length; i++) u[i] = (1.0 - rho) * indep[i] + rho * risk[i];
        return normalizeMeanOne(u);
    }

    public static double[] normalizeMeanOne(double[] raw) {
        if (raw == null || raw.length == 0) throw new IllegalArgumentException("utility vector must not be empty");
        double maximum = 0.0;
        for (double v : raw) {
            if (!Double.isFinite(v) || v < 0) throw new IllegalArgumentException("utility protocol produced invalid value");
            maximum = Math.max(maximum, v);
        }
        double[] out = Arrays.copyOf(raw, raw.length);
        if (maximum == 0) {
            Arrays.fill(out, 1.0);
            return out;
        }
        // Scale before summation: finite inputs near Double.MAX_VALUE must not become all zeros.
        double scaledSum = 0.0;
        for (double v : raw) scaledSum += v / maximum;
        double scaledMean = scaledSum / raw.length;
        for (int i = 0; i < out.length; i++) out[i] = (raw[i] / maximum) / scaledMean;
        return out;
    }

    private static double medianSorted(double[] s) {
        int n = s.length;
        return (n % 2 == 1) ? s[n / 2] : 0.5 * (s[n / 2 - 1] + s[n / 2]);
    }
}
