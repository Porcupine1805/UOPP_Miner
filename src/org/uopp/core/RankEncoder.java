package org.uopp.core;

import java.util.Arrays;

public final class RankEncoder {
    private RankEncoder() {}

    /** Returns null when a tie exists (strict-binary OPP semantics). */
    public static Pattern encode(double[] x, int start, int length) {
        if(x==null||length<1||start<0||start>x.length-length)throw new IllegalArgumentException("invalid rank window");
        for(int j=start;j<start+length;j++)if(!Double.isFinite(x[j]))throw new IllegalArgumentException("rank values must be finite");
        double[] copy = new double[length];
        System.arraycopy(x, start, copy, 0, length);
        double[] sorted = Arrays.copyOf(copy, length);
        Arrays.sort(sorted);
        for (int i = 1; i < length; i++) {
            if (sorted[i - 1] == sorted[i]) return null;
        }
        int[] ranks = new int[length];
        for (int i = 0; i < length; i++) {
            int pos = Arrays.binarySearch(sorted, copy[i]);
            ranks[i] = pos + 1;
        }
        return new Pattern(ranks);
    }

    /**
     * Right-extends a known occurrence of parent using rank insertion in O(m).
     * Returns null if the new point ties any point of the parent occurrence.
     */
    public static Pattern extend(Pattern parent, double[] x, int start) {
        int m = parent.length();
        int newRank = extensionRank(x, start, m);
        return newRank == 0 ? null : insertRank(parent, newRank);
    }

    /** 0 denotes a strict-order tie, including -0.0 and +0.0. */
    public static int extensionRank(double[] x, int start, int m) {
        double nv = x[start + m];
        int less = 0;
        for (int j = 0; j < m; j++) {
            if (x[start + j] == nv) return 0;
            if (x[start + j] < nv) less++;
        }
        return less + 1;
    }

    public static Pattern insertRank(Pattern parent, int newRank) {
        int m = parent.length();
        int[] child = new int[m + 1];
        for (int j = 0; j < m; j++) {
            int r = parent.get(j);
            child[j] = r >= newRank ? r + 1 : r;
        }
        child[m] = newRank;
        return new Pattern(child);
    }
}
