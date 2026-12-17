package org.uopp.core;

import java.util.ArrayList;
import java.util.Collections;
import java.util.List;
import java.util.Comparator;

public final class PatternStats implements Comparable<PatternStats> {
    /** Total order for reporting: score desc, support desc, pattern asc. */
    public static final Comparator<PatternStats> BEST_FIRST = (a,b) -> b.compareTo(a);
    public final Pattern pattern;
    public final List<Integer> starts; // zero-based
    public final int support;
    public final double utilityScore;
    public final double stability;
    public final double score;
    public final double ruob;
    public final ExactRational exactScore, exactRuob;

    public PatternStats(Pattern pattern, List<Integer> starts, double utilityScore,
                        double stability, double score, double ruob) {
        this(pattern, starts, utilityScore, stability, score, ruob, null, null);
    }

    public PatternStats(Pattern pattern, List<Integer> starts, double utilityScore, double stability,
                        double score, double ruob, ExactRational exactScore, ExactRational exactRuob) {
        this.exactScore=exactScore; this.exactRuob=exactRuob;
        this.pattern = pattern;
        this.starts = IntStarts.snapshot(starts);
        this.support = starts.size();
        this.utilityScore = utilityScore;
        this.stability = stability;
        this.score = score;
        this.ruob = ruob;
    }

    @Override public int compareTo(PatternStats o) {
        if ((exactScore==null)!=(o.exactScore==null)) throw new IllegalArgumentException("cannot compare mixed arithmetic policies");
        int c = exactScore==null ? Double.compare(this.score, o.score) : exactScore.compareTo(o.exactScore);
        if (c != 0) return c;
        c = Integer.compare(this.support, o.support);
        if (c != 0) return c;
        return -this.pattern.compareTo(o.pattern); // deterministic heap order
    }
}
