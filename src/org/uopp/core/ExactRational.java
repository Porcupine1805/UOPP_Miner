package org.uopp.core;

import java.math.BigDecimal;
import java.math.BigInteger;
import java.math.MathContext;

/** Reduced rational. Input conversion preserves the exact value of parsed binary64. */
public final class ExactRational implements Comparable<ExactRational> {
    public static final ExactRational ZERO = new ExactRational(BigInteger.ZERO, BigInteger.ONE);
    public final BigInteger numerator, denominator;
    public ExactRational(BigInteger n, BigInteger d) {
        if (d.signum() == 0) throw new IllegalArgumentException("zero denominator");
        if (d.signum() < 0) { n = n.negate(); d = d.negate(); }
        BigInteger g = n.gcd(d);
        numerator = n.divide(g); denominator = d.divide(g);
    }
    public static ExactRational fromDouble(double x) {
        if (!Double.isFinite(x)) throw new IllegalArgumentException("finite input required");
        long bits = Double.doubleToLongBits(x);
        int field = (int)((bits >>> 52) & 0x7ffL);
        long mantissa = bits & ((1L << 52) - 1);
        if (field != 0) mantissa |= 1L << 52;
        if (mantissa == 0) return ZERO;
        BigInteger n = BigInteger.valueOf(mantissa);
        if (bits < 0) n = n.negate();
        int exponent = field == 0 ? -1074 : field - 1023 - 52;
        return exponent >= 0 ? new ExactRational(n.shiftLeft(exponent), BigInteger.ONE)
                : new ExactRational(n, BigInteger.ONE.shiftLeft(-exponent));
    }
    public ExactRational add(ExactRational b) {
        if (numerator.signum() == 0) return b;
        if (b.numerator.signum() == 0) return this;
        BigInteger g = denominator.gcd(b.denominator);
        BigInteger aScale = b.denominator.divide(g), bScale = denominator.divide(g);
        return new ExactRational(numerator.multiply(aScale).add(b.numerator.multiply(bScale)), denominator.multiply(aScale));
    }
    public ExactRational subtract(ExactRational b) {
        return add(new ExactRational(b.numerator.negate(), b.denominator));
    }
    public ExactRational divide(int d) {
        if (d <= 0) throw new IllegalArgumentException("positive divisor required");
        return new ExactRational(numerator, denominator.multiply(BigInteger.valueOf(d)));
    }
    @Override public int compareTo(ExactRational b) {
        return numerator.multiply(b.denominator).compareTo(b.numerator.multiply(denominator));
    }
    public double displayDouble() {
        return new BigDecimal(numerator).divide(new BigDecimal(denominator), MathContext.DECIMAL128).doubleValue();
    }
    @Override public String toString() { return numerator + "/" + denominator; }
}
