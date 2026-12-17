package org.uopp.core;

import java.util.Arrays;

/** Immutable series. A nonnegative segment tree avoids subtraction of huge prefixes. */
public final class TimeSeries {
    public final String name;
    // Package-private read access for miners; public clients receive defensive copies.
    final double[] values;
    final double[] utilities;
    private final double[] utilityTree;
    private final double[] timestamps;
    private final int[] missingPrefix;
    public TimeSeries(String name,double[] values,double[] utilities) {
        this(name, values, utilities, null, null);
    }

    TimeSeries(String name, double[] values, double[] utilities, double[] timestamps, int[] missingPrefix) {
        if(values==null||utilities==null||values.length!=utilities.length||values.length<2)
            throw new IllegalArgumentException("values/utilities must have the same length >= 2");
        if(values.length>Integer.MAX_VALUE/2)throw new IllegalArgumentException("series too long");
        this.name=name==null?"series":name;
        this.values=Arrays.copyOf(values,values.length);
        this.utilities=Arrays.copyOf(utilities,utilities.length);
        this.timestamps = timestamps;
        this.missingPrefix = missingPrefix;
        int n=utilities.length;utilityTree=new double[2*n];
        for(int i=0;i<n;i++) {
            if(!Double.isFinite(values[i]))throw new IllegalArgumentException("non-finite value at "+i);
            if(!Double.isFinite(utilities[i])||utilities[i]<0)throw new IllegalArgumentException("utilities must be finite and nonnegative; index="+i);
            utilityTree[n+i]=utilities[i];
        }
        for(int i=n-1;i>0;i--)utilityTree[i]=utilityTree[2*i]+utilityTree[2*i+1];
        if(!Double.isFinite(utilityTree[1]))throw new IllegalArgumentException("utility total overflow; rescale utilities");
    }
    public boolean hasObservationMask() { return missingPrefix != null; }
    public boolean isObserved(int start, int length) {
        return missingPrefix == null || missingPrefix[start + length] == missingPrefix[start];
    }
    public int length(){return values.length;}
    public double[] valuesCopy(){return Arrays.copyOf(values,values.length);}
    public double[] utilitiesCopy(){return Arrays.copyOf(utilities,utilities.length);}
    public double utilitySum(int start,int length) {
        if(start<0||length<1||start>utilities.length-length)throw new IndexOutOfBoundsException("invalid utility window");
        int left=utilities.length+start,right=left+length;double a=0,b=0;
        while(left<right){if((left&1)!=0)a+=utilityTree[left++];if((right&1)!=0)b=utilityTree[--right]+b;left>>=1;right>>=1;}
        return a+b;
    }
    public double averageUtility(int start,int length){return utilitySum(start,length)/length;}
    /** lambda=0 means no forgetting; age is measured from the last series index. */
    public double decayAtEnd(int endIndexInclusive,double lambda) {
        if(!Double.isFinite(lambda)||lambda<0||endIndexInclusive<0||endIndexInclusive>=values.length)
            throw new IllegalArgumentException("finite nonnegative lambda and valid end index required");
        return lambda==0?1:Math.exp(-lambda*((values.length-1)-endIndexInclusive));
    }

    double decayAtEnd(int end, MinerConfig cfg) {
        if (cfg.halfLifeSeconds == 0) return decayAtEnd(end, cfg.lambda);
        if (timestamps == null) throw new IllegalArgumentException("timestamp decay requires time_seconds");
        return Math.exp(-Math.log(2.0) * ((timestamps[length() - 1] - timestamps[end]) / cfg.halfLifeSeconds));
    }
}
