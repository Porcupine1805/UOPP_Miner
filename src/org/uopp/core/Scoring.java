package org.uopp.core;

import java.util.List;

public final class Scoring {
    private Scoring() {}

    public static PatternStats stats(TimeSeries ts, Pattern p, List<Integer> starts, MinerConfig cfg) {
        return stats(ts, p, starts, cfg, null, true);
    }

    static PatternStats stats(TimeSeries ts, Pattern p, List<Integer> starts, MinerConfig cfg,
                              RUOBCache cache, boolean calculateBound) {
        int m = p.length();
        double util = 0.0;
        for (int s : starts) util += contribution(ts, s, m, cfg);
        double stability = starts.size() == 2 && cfg.singleGapStable ? 1.0 : stability(starts);
        double score = util * (cfg.alpha + (1.0 - cfg.alpha) * stability);
        double ruob = !calculateBound ? Double.NaN : cache == null
                ? remainingUtilityOrderBound(ts, starts, m, cfg)
                : cache.bound(starts, m);
        if (!Double.isFinite(util) || !Double.isFinite(score) || (calculateBound && !Double.isFinite(ruob)))
            throw new IllegalArgumentException("score overflow; rescale utilities");
        return new PatternStats(p, starts, util, stability, score, ruob);
    }

    static double contribution(TimeSeries ts, int start, int length, MinerConfig cfg) {
        return ts.decayAtEnd(start + length - 1, cfg) * ts.averageUtility(start, length);
    }

    /** Gap regularity in [0,1], using 1/(1+CV); set to 0 when fewer than three occurrences. */
    public static double stability(List<Integer> starts) {
        if(starts.size()<3)return 0.0;
        long sum=0,squares=0;
        for(int i=1;i<starts.size();i++) {
            long gap=(long)starts.get(i)-starts.get(i-1);
            if(gap<=0)throw new IllegalArgumentException("occurrences must be strictly increasing");
            sum+=gap;squares+=gap*gap;
        }
        return stabilityFromGapMoments(starts.size()-1,sum,squares);
    }

    /** CV=sqrt(g*sum(gap^2)-sum(gap)^2)/sum(gap). Exact integer moments remove order-dependent ties. */
    static double stabilityFromGapMoments(long gaps,long sum,long squares) {
        if(gaps<2||sum<=0)return 0.0;
        java.math.BigInteger total=java.math.BigInteger.valueOf(sum);
        java.math.BigInteger numerator=java.math.BigInteger.valueOf(gaps)
                .multiply(java.math.BigInteger.valueOf(squares)).subtract(total.multiply(total));
        return 1.0/(1.0+Math.sqrt(numerator.doubleValue())/sum);
    }

    /**
     * RUOB(p) = sum over parent occurrence starts s of the best possible decayed average utility
     * among every right-extended window starting at s up to maxLen.
     */
    public static double remainingUtilityOrderBound(TimeSeries ts, List<Integer> starts, int m,
                                                     int maxLen, double lambda) {
        MinerConfig cfg = new MinerConfig();
        cfg.maxLen = maxLen;
        cfg.lambda = lambda;
        return remainingUtilityOrderBound(ts, starts, m, cfg);
    }

    private static double remainingUtilityOrderBound(TimeSeries ts, List<Integer> starts, int m, MinerConfig cfg) {
        double total = 0.0;
        int n = ts.length();
        for (int s : starts) {
            double best = 0.0;
            int lim = Math.min(cfg.maxLen, n - s);
            for (int len = m; len <= lim; len++) {
                double v = contribution(ts, s, len, cfg);
                if (v > best) best = v;
            }
            total += best;
        }
        return total;
    }
}
