package org.uopp.core;

import java.util.List;

public final class MinerResult {
    public final List<PatternStats> patterns;
    public long nodesVisited;
    public long generatedChildren;
    public long utilityPrunes;
    public long supportPrunes;
    public long tieWindowsSkipped;
    public long runtimeNanos;
    public long approxPeakBytes;
    public boolean boundCacheUsed;

    public MinerResult(List<PatternStats> patterns) { this.patterns = patterns; }
}
