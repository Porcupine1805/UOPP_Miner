package org.uopp.core;

import java.io.*;
import java.nio.charset.StandardCharsets;
import java.nio.file.*;
import java.util.*;

public final class CsvIO {
    private CsvIO() {}

    public static TimeSeries readSeries(Path path, String utilityModel, long seed, double sigma, double rho) throws IOException {
        return readSeries(path, utilityModel, seed, sigma, rho, false, false);
    }

    public static TimeSeries readSeries(Path path, String utilityModel, long seed, double sigma, double rho,
                                        boolean readTimestamps, boolean observedOnly) throws IOException {
        DoubleBuffer vals = new DoubleBuffer();
        DoubleBuffer extU = new DoubleBuffer();
        boolean hasUtility = false;
        DoubleBuffer times = readTimestamps ? new DoubleBuffer() : null;
        BitSet missing = observedOnly ? new BitSet() : null;
        double previousTime = Double.NEGATIVE_INFINITY;
        int valueCol = 0, utilityCol = -1, timeCol = -1, observedCol = -1;
        try (BufferedReader reader = Files.newBufferedReader(path, StandardCharsets.UTF_8)) {
            String first;
            int li = 0;
            do { first = reader.readLine(); li++; }
            while (first != null && (first.isBlank() || first.stripLeading().startsWith("#")));
            if (first == null) throw new IOException("Empty series: " + path);
            first = first.replace("\uFEFF", "");
            String[] h = split(first);
            boolean header = false;
            boolean valueHeader = false;
            for (int i = 0; i < h.length; i++) {
                String s = h[i].trim().toLowerCase(Locale.ROOT);
                if (s.equals("value") || s.equals("x")) { valueCol = i; header = true; valueHeader = true; }
                if (s.equals("utility") || s.equals("u")) { utilityCol = i; hasUtility = true; header = true; }
                if (s.equals("time_seconds")) timeCol = i;
                if (s.equals("observed")) observedCol = i;
            }
            if (header && !valueHeader) throw new IOException("Header must declare value or x: " + path);
            if (readTimestamps && (!valueHeader || timeCol < 0))
                throw new IOException("Timestamp decay requires a time_seconds header: " + path);
            if (observedOnly && (!valueHeader || observedCol < 0))
                throw new IOException("Observed-only mining requires an observed header: " + path);
            String line = header ? reader.readLine() : first;
            if (header) li++;
            while (line != null) {
                if (line.isBlank() || line.stripLeading().startsWith("#")) {
                    line = reader.readLine(); li++; continue;
                }
                String[] a = split(line);
                try {
                    if (readTimestamps) {
                        double timestamp = Double.parseDouble(a[timeCol].trim());
                        if (!Double.isFinite(timestamp) || timestamp <= previousTime)
                            throw new NumberFormatException("time_seconds must be finite and strictly increasing");
                        times.add(timestamp);
                        previousTime = timestamp;
                    }
                    if (observedOnly) {
                        switch (a[observedCol].trim()) {
                            case "0" -> missing.set(vals.size);
                            case "1" -> { }
                            default -> throw new NumberFormatException("observed must be 0 or 1");
                        }
                    }
                    vals.add(Double.parseDouble(a[valueCol].trim()));
                    if (hasUtility) extU.add(Double.parseDouble(a[utilityCol].trim()));
                } catch (NumberFormatException | ArrayIndexOutOfBoundsException ex) {
                    throw new IOException("Cannot parse line " + li + " in " + path + ": " + line, ex);
                }
                line = reader.readLine(); li++;
            }
        }
        double[] x = vals.toArray();
        if (x.length < 2) throw new IOException("Need at least two data points: " + path);
        double[] u;
        switch (utilityModel.toLowerCase(Locale.ROOT)) {
            case "external" -> {
                if (!hasUtility || extU.size != x.length) throw new IOException("external utility requested but utility column missing/incomplete");
                u = extU.toArray();
            }
            case "constant" -> u = UtilityModels.constant(x);
            case "delta" -> u = UtilityModels.deltaRisk(x);
            case "magnitude" -> u = UtilityModels.robustMagnitude(x);
            case "synthetic" -> u = UtilityModels.synthetic(x, seed, sigma, rho);
            default -> throw new IOException("Unknown utility model: " + utilityModel);
        }
        String name = path.getFileName().toString().replaceFirst("\\.[^.]+$", "");
        double[] timestamps = readTimestamps ? times.toArray() : null;
        if (readTimestamps && !Double.isFinite(timestamps[x.length - 1] - timestamps[0]))
            throw new IOException("Timestamp span must be finite: " + path);
        int[] missingPrefix = observedOnly ? new int[x.length + 1] : null;
        if (observedOnly)
            for (int i = 0; i < x.length; i++) missingPrefix[i + 1] = missingPrefix[i] + (missing.get(i) ? 1 : 0);
        return new TimeSeries(name, x, u, timestamps, missingPrefix);
    }

    private static String[] split(String s) { return s.split("[,;\\t]", -1); }

    private static final class DoubleBuffer {
        private double[] data = new double[1024];
        private int size;
        void add(double value) {
            if (size == data.length) data = Arrays.copyOf(data, size + (size >> 1));
            data[size++] = value;
        }
        double[] toArray() { return Arrays.copyOf(data, size); }
    }

    private static void createParent(Path path) throws IOException {
        Path parent = path.toAbsolutePath().getParent();
        if (parent != null) Files.createDirectories(parent);
    }

    private static String csvField(String text) { return "\"" + text.replace("\"", "\"\"") + "\""; }

    public static void writePatterns(Path path, TimeSeries ts, String miner, MinerConfig cfg, MinerResult r) throws IOException {
        createParent(path);
        try (BufferedWriter w = Files.newBufferedWriter(path, StandardCharsets.UTF_8)) {
            w.write("dataset,miner,mode,pattern,length,support,utility_score,stability,score,ruob,occurrence_starts_1based"
                    + (cfg.arithmetic==MinerConfig.Arithmetic.EXACT_RATIONAL?",arithmetic,score_exact,ruob_exact":"") + "\n");
            for (PatternStats s : r.patterns) {
                w.write(String.format(Locale.US, "%s,%s,%s,%s,%d,%d,%.17g,%.17g,%.17g,%.17g,\"",
                        csvField(ts.name), miner, cfg.mode, s.pattern, s.pattern.length(), s.support,
                        s.utilityScore, s.stability, s.score, s.ruob));
                boolean first = true;
                for (int start : s.starts) {
                    if (!first) w.write(';');
                    w.write(Integer.toString(start + 1)); first = false;
                }
                w.write("\"");
                if(cfg.arithmetic==MinerConfig.Arithmetic.EXACT_RATIONAL) {
                    if(s.exactScore==null||s.exactRuob==null)throw new IOException("Missing exact output keys");
                    w.write(",exact-rational,"+s.exactScore+","+s.exactRuob);
                }
                w.newLine();
            }
        }
    }

    public static void appendSummary(Path path, TimeSeries ts, String miner, MinerConfig cfg, MinerResult r) throws IOException {
        appendSummary(path,ts,miner,cfg,r,0,42,"unspecified");
    }

    /** Full-precision configuration; never append new-schema rows below a legacy header. */
    public static void appendSummary(Path path, TimeSeries ts, String miner, MinerConfig cfg,
                                     MinerResult r,int warmups,long seed,String utilityModel) throws IOException {
        createParent(path);
        String header="dataset,n,miner,mode,k,min_support,min_utility,max_len,lambda,alpha,use_bound,output_size,runtime_ms,approx_memory_mb,nodes_visited,generated_children,utility_prunes,support_prunes,tie_windows_skipped,min_len,min_stability,bound_cache,warmups,utility_seed,utility_model";
        if(cfg.arithmetic==MinerConfig.Arithmetic.EXACT_RATIONAL)header+=",arithmetic";
        boolean variant = cfg.singleGapStable || cfg.halfLifeSeconds > 0 || ts.hasObservationMask();
        if(variant)header+=",short_stability,half_life_seconds,observed_only";
        boolean exists=Files.exists(path)&&Files.size(path)>0;
        if(exists){try(BufferedReader reader=Files.newBufferedReader(path,StandardCharsets.UTF_8)){
            if(!header.equals(reader.readLine()))throw new IOException("Summary schema differs; use a fresh output CSV: "+path);
        }}
        try(BufferedWriter w=Files.newBufferedWriter(path,StandardCharsets.UTF_8,StandardOpenOption.CREATE,StandardOpenOption.APPEND)){
            if(!exists){w.write(header);w.newLine();}
            w.write(String.join(",",csvField(ts.name),Integer.toString(ts.length()),miner,cfg.mode.toString(),
                Integer.toString(cfg.k),Integer.toString(cfg.minSupport),Double.toString(cfg.minUtility),
                Integer.toString(cfg.maxLen),Double.toString(cfg.lambda),Double.toString(cfg.alpha),
                Boolean.toString(cfg.useUtilityBound),Integer.toString(r.patterns.size()),
                Double.toString(r.runtimeNanos/1e6),Double.toString(r.approxPeakBytes/(1024.0*1024.0)),
                Long.toString(r.nodesVisited),Long.toString(r.generatedChildren),Long.toString(r.utilityPrunes),
                Long.toString(r.supportPrunes),Long.toString(r.tieWindowsSkipped),Integer.toString(cfg.minLen),
                Double.toString(cfg.minStability),Boolean.toString(cfg.cacheUtilityBound),Integer.toString(warmups),
                Long.toString(seed),csvField(utilityModel)));
            if(cfg.arithmetic==MinerConfig.Arithmetic.EXACT_RATIONAL)w.write(",exact-rational");
            if(variant)w.write(","+(cfg.singleGapStable?"single-gap":"zero")+","+cfg.halfLifeSeconds+","+ts.hasObservationMask());
            w.newLine();
        }
    }
}
