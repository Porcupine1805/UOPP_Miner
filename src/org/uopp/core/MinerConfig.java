package org.uopp.core;

public final class MinerConfig {
    public enum Mode { THRESHOLD, TOPK }
    public enum Arithmetic { BINARY64, EXACT_RATIONAL }
    public Arithmetic arithmetic = Arithmetic.BINARY64;
    public Mode mode = Mode.TOPK;
    public int minLen = 2;
    public int maxLen = 8;
    public int minSupport = 1;
    public double minUtility = 0.0;
    public double minStability = 0.0;
    public int k = 20;
    public double lambda = 0.0;
    /** Positive elapsed-time half-life in seconds. Zero selects positional lambda. */
    public double halfLifeSeconds = 0.0;
    public boolean singleGapStable = false;
    /** score = utilityScore * (alpha + (1-alpha)*stability), alpha in [0,1]. */
    public double alpha = 1.0;
    public boolean useUtilityBound = true;
    public boolean cacheUtilityBound = true;

    public void validate(int n) {
        if (arithmetic == null) throw new IllegalArgumentException("arithmetic policy required");
        if (arithmetic == Arithmetic.EXACT_RATIONAL && (alpha != 1.0 || lambda != 0.0
                || minStability != 0.0 || cacheUtilityBound || halfLifeSeconds != 0.0 || singleGapStable))
            throw new IllegalArgumentException("exact-rational requires alpha=1, lambda=0, minStability=0, boundCache=false; no exact bound cache is implemented");
        if (mode == null || !Double.isFinite(minUtility) || !Double.isFinite(minStability)
                || !Double.isFinite(lambda) || !Double.isFinite(alpha))
            throw new IllegalArgumentException("mode and numeric configuration must be valid and finite");
        if (minLen < 2 || maxLen < minLen || maxLen > n) throw new IllegalArgumentException("invalid length range");
        if (minSupport < 1) throw new IllegalArgumentException("minSupport must be >=1");
        if (minUtility < 0) throw new IllegalArgumentException("minUtility must be >=0");
        if (minStability < 0 || minStability > 1) throw new IllegalArgumentException("minStability must be [0,1]");
        if (mode == Mode.TOPK && k < 1) throw new IllegalArgumentException("k must be >=1");
        if (lambda < 0) throw new IllegalArgumentException("lambda must be >=0");
        if (!Double.isFinite(halfLifeSeconds) || halfLifeSeconds < 0 || (halfLifeSeconds > 0 && lambda != 0))
            throw new IllegalArgumentException("timestamp half-life must be finite and positive when enabled, with lambda=0");
        if (alpha < 0 || alpha > 1) throw new IllegalArgumentException("alpha must be [0,1]");
    }
}
