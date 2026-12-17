package org.uopp.cli;

import org.uopp.core.*;
import java.lang.management.ManagementFactory;
import java.nio.file.*;
import java.util.*;

public final class Main {
    public static void main(String[] args) throws Exception {
        Map<String,String> a = parse(args);
        if (a.containsKey("help") || !a.containsKey("input")) { usage(); return; }
        Path input = Path.of(a.get("input"));
        String utilityModel = a.getOrDefault("utility", "external");
        long seed = Long.parseLong(a.getOrDefault("seed", "42"));
        double sigma = Double.parseDouble(a.getOrDefault("sigma", "1.0"));
        double rho = Double.parseDouble(a.getOrDefault("rho", "0.0"));
        boolean observedOnly = flag(a, "observedOnly");
        if (observedOnly && !Set.of("external", "constant").contains(utilityModel.toLowerCase(Locale.ROOT)))
            throw new IllegalArgumentException("observedOnly requires external or constant utility");
        boolean telemetry = flag(a, "telemetry");
        long loadStart = System.nanoTime();
        TimeSeries ts = CsvIO.readSeries(input, utilityModel, seed, sigma, rho,
                a.containsKey("halfLifeSeconds"), observedOnly);
        long loadNanos = System.nanoTime() - loadStart;

        MinerConfig c = new MinerConfig();
        c.mode = switch (a.getOrDefault("mode", "topk").toLowerCase(Locale.ROOT)) {
            case "threshold" -> MinerConfig.Mode.THRESHOLD;
            case "topk" -> MinerConfig.Mode.TOPK;
            default -> throw new IllegalArgumentException("mode must be topk|threshold");
        };
        c.arithmetic = switch(a.getOrDefault("arithmetic","binary64")) {
            case "binary64" -> MinerConfig.Arithmetic.BINARY64;
            case "exact-rational" -> MinerConfig.Arithmetic.EXACT_RATIONAL;
            default -> throw new IllegalArgumentException("arithmetic must be binary64|exact-rational");
        };
        c.k = Integer.parseInt(a.getOrDefault("k", "20"));
        c.minLen = Integer.parseInt(a.getOrDefault("minLen", "2"));
        c.maxLen = Math.min(Integer.parseInt(a.getOrDefault("maxLen", "8")), ts.length());
        c.minSupport = Integer.parseInt(a.getOrDefault("minSupport", "1"));
        c.minUtility = Double.parseDouble(a.getOrDefault("minUtility", "0"));
        c.minStability = Double.parseDouble(a.getOrDefault("minStability", "0"));
        c.lambda = Double.parseDouble(a.getOrDefault("lambda", "0"));
        c.halfLifeSeconds = Double.parseDouble(a.getOrDefault("halfLifeSeconds", "0"));
        if (a.containsKey("halfLifeSeconds") && !(c.halfLifeSeconds > 0))
            throw new IllegalArgumentException("halfLifeSeconds must be positive");
        c.singleGapStable = switch (a.getOrDefault("shortStability", "zero")) {
            case "zero" -> false;
            case "single-gap" -> true;
            default -> throw new IllegalArgumentException("shortStability must be zero|single-gap");
        };
        c.alpha = Double.parseDouble(a.getOrDefault("alpha", "1"));
        String miner = a.getOrDefault("miner", "growth").toLowerCase(Locale.ROOT);
        c.useUtilityBound = !Set.of("nobound", "indexed").contains(miner);
        String cache = a.getOrDefault("boundCache", "true");
        if (!cache.equals("true") && !cache.equals("false")) throw new IllegalArgumentException("boundCache must be true|false");
        c.cacheUtilityBound = Boolean.parseBoolean(cache);
        int warmups = Integer.parseInt(a.getOrDefault("warmups", "0"));
        if (warmups < 0) throw new IllegalArgumentException("warmups must be >=0");
        for (int i = 0; i < warmups; i++) mine(ts, c, miner);

        long[] beforeGc = telemetry ? gcTotals() : null;
        MinerResult r = mine(ts, c, miner);
        if (telemetry) {
            long[] afterGc = gcTotals();
            System.out.printf(Locale.ROOT, "telemetry load_ms=%.6f mining_gc_count=%d mining_gc_ms=%d processors=%d cache_used=%b%n",
                    loadNanos / 1e6, afterGc[0] - beforeGc[0], afterGc[1] - beforeGc[1],
                    Runtime.getRuntime().availableProcessors(), r.boundCacheUsed);
        }
        Path out = Path.of(a.getOrDefault("out", "results/patterns.csv"));
        Path summary = Path.of(a.getOrDefault("summary", "results/benchmark_summary.csv"));
        CsvIO.writePatterns(out, ts, miner, c, r);
        CsvIO.appendSummary(summary, ts, miner, c, r, warmups, seed, utilityModel);
        System.out.printf(Locale.US, "dataset=%s n=%d miner=%s mode=%s output=%d runtime=%.3f ms nodes=%d prunedU=%d warmups=%d boundCache=%s%n",
                ts.name, ts.length(), miner, c.mode, r.patterns.size(), r.runtimeNanos/1e6, r.nodesVisited, r.utilityPrunes, warmups, c.cacheUtilityBound);
    }

    public static MinerResult mine(TimeSeries ts, MinerConfig c, String miner) {
        c.validate(ts.length());
        if ((miner.equals("author-opp") || c.arithmetic == MinerConfig.Arithmetic.EXACT_RATIONAL)
                && (ts.hasObservationMask() || c.halfLifeSeconds > 0 || c.singleGapStable))
            throw new IllegalArgumentException("author-opp and exact-rational require the original data and scoring policies");
        if (miner.equals("author-opp")) {
            try {
                return (MinerResult)Class.forName("org.uopp.authoropp.AuthorOppMiner").getMethod("mine", TimeSeries.class, MinerConfig.class).invoke(null, ts, c);
            } catch (java.lang.reflect.InvocationTargetException ex) {
                Throwable cause=ex.getCause();
                if(cause instanceof RuntimeException error) throw error;
                throw new IllegalStateException("Author-derived adapter failed",cause);
            } catch (ReflectiveOperationException ex) {
                throw new IllegalStateException("Build the optional author-OPP adapter and add its classes to the classpath; see completion_20261016/build_author_opp.py",ex);
            }
        }
        if(c.arithmetic==MinerConfig.Arithmetic.EXACT_RATIONAL) return ExactRationalMiner.mine(ts,c,miner);

        MinerResult r;
        if (miner.equals("naive")) r = new NaiveUOPPMiner(ts, c).mine();
        else if (miner.equals("indexed")) r = IndexedUOPPMiner.mine(ts, c);
        else if (miner.equals("growth") || miner.equals("nobound")) r = new UOPPGrowthMiner(ts, c).mine();
        else if (miner.equals("frequency") || miner.equals("recency") || miner.equals("stability")) r = SelectionBaselines.mine(ts, c, miner);
        else if (miner.startsWith("window-")) r = WindowBaselineMiner.mine(ts,c,miner);
        else throw new IllegalArgumentException("miner must be naive|growth|nobound|indexed|frequency|recency|stability|window-frequency|window-recency|window-stability|window-utility");

        return r;
    }

    private static boolean flag(Map<String, String> args, String key) {
        return switch (args.getOrDefault(key, "false")) {
            case "true" -> true;
            case "false" -> false;
            default -> throw new IllegalArgumentException(key + " must be true|false");
        };
    }

    private static long[] gcTotals() {
        long count = 0, millis = 0;
        for (var bean : ManagementFactory.getGarbageCollectorMXBeans()) {
            count += Math.max(0, bean.getCollectionCount());
            millis += Math.max(0, bean.getCollectionTime());
        }
        return new long[]{count, millis};
    }

    private static Map<String,String> parse(String[] args) {
        Map<String,String> m = new HashMap<>();
        Set<String> allowed = Set.of("help","input","utility","seed","sigma","rho","mode","k","minLen","maxLen","minSupport",
                "minUtility","minStability","lambda","alpha","miner","out","summary","warmups","boundCache","arithmetic",
                "shortStability","halfLifeSeconds","observedOnly","telemetry");
        for (int i = 0; i < args.length; i++) {
            String s = args[i];
            if (!s.startsWith("--")) throw new IllegalArgumentException("Unexpected argument " + s);
            String k = s.substring(2);
            if (!allowed.contains(k) || m.containsKey(k)) throw new IllegalArgumentException("Unknown or duplicate option " + s);
            if (k.equals("help")) { m.put(k, "true"); continue; }
            if (i + 1 >= args.length) throw new IllegalArgumentException("Missing value for " + s);
            m.put(k, args[++i]);
        }
        return m;
    }

    private static void usage() {
        System.out.println("UOPP clean-room reference implementation\n" +
                "Required: --input FILE\n" +
                "Options: --utility external|constant|delta|magnitude|synthetic --miner naive|growth|nobound|frequency|recency|stability\n" +
                "         --mode topk|threshold --k N --minSupport N --minUtility X --minStability X\n" +
                "         --minLen N --maxLen N --lambda X --alpha X --seed N --sigma X --rho X\n" +
                "         --out FILE --summary FILE --warmups N --boundCache true|false\n" +
                "         Additional miners: indexed|window-utility|window-frequency|window-recency|window-stability|author-opp\n" +
                "         --shortStability zero|single-gap --halfLifeSeconds H (time_seconds column; lambda=0)\n" +
                "         --observedOnly true|false (observed column 0|1) --telemetry true|false\n" +
                "         --arithmetic binary64|exact-rational (exact: alpha=1,lambda=0,minStability=0,boundCache=false)");
    }
}
