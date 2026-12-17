package org.uopp.core;

import java.util.Arrays;

/** Strict order-preserving pattern encoded as 1..m ranks. */
public final class Pattern implements Comparable<Pattern> {
    private final int[] ranks;
    private final int hash;

    public Pattern(int[] ranks) {
        if(ranks==null||ranks.length==0)throw new IllegalArgumentException("nonempty rank permutation required");
        boolean[] seen=new boolean[ranks.length+1];
        for(int rank:ranks){if(rank<1||rank>ranks.length||seen[rank])throw new IllegalArgumentException("ranks must be a permutation of 1..m");seen[rank]=true;}
        this.ranks = Arrays.copyOf(ranks, ranks.length);
        this.hash = Arrays.hashCode(this.ranks);
    }

    public int length() { return ranks.length; }
    public int get(int i) { return ranks[i]; }
    public int[] toArray() { return Arrays.copyOf(ranks, ranks.length); }

    @Override public boolean equals(Object o) {
        return (o instanceof Pattern p) && Arrays.equals(ranks, p.ranks);
    }
    @Override public int hashCode() { return hash; }

    @Override public int compareTo(Pattern other) {
        int n = Math.min(ranks.length, other.ranks.length);
        for (int i = 0; i < n; i++) {
            int c = Integer.compare(ranks[i], other.ranks[i]);
            if (c != 0) return c;
        }
        return Integer.compare(ranks.length, other.ranks.length);
    }

    @Override public String toString() {
        StringBuilder sb = new StringBuilder();
        for (int i = 0; i < ranks.length; i++) {
            if (i > 0) sb.append('-');
            sb.append(ranks[i]);
        }
        return sb.toString();
    }
}
