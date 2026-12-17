package org.uopp.test;

import org.uopp.core.*;
import java.io.*;
import java.util.*;
import java.util.stream.Collectors;

/** Streams decimal fixtures and returns the unfiltered inventory, ranked outputs and actual prune decisions. */
public final class ReviewerNumericsBatch {
    public static void main(String[] args) throws IOException {
        var input = new BufferedReader(new InputStreamReader(System.in));
        var output = new BufferedWriter(new OutputStreamWriter(System.out));
        for (String line; (line = input.readLine()) != null; ) {
            String[] fields = line.split("\t");
            TimeSeries series = new TimeSeries(fields[0], vector(fields[1]), vector(fields[2]));
            MinerConfig c = new MinerConfig();
            c.minLen = 2;
            c.maxLen = Integer.parseInt(fields[3]);
            c.alpha = Double.parseDouble(fields[4]);
            c.lambda = Double.parseDouble(fields[5]);
            c.k = Integer.parseInt(fields[6]);
            c.mode = MinerConfig.Mode.THRESHOLD;
            for (PatternStats st : new NaiveUOPPMiner(series, c).mine().patterns) {
                String starts = st.starts.stream().map(String::valueOf).collect(Collectors.joining(","));
                output.write(String.join("\t", "I", st.pattern.toString(), starts, Double.toString(st.utilityScore),
                        Double.toString(st.stability), Double.toString(st.score), Double.toString(st.ruob)));
                output.newLine();
            }
            c.minSupport = Integer.parseInt(fields[7]);
            c.minUtility = Double.parseDouble(fields[8]);
            c.minStability = Double.parseDouble(fields[9]);
            for (MinerConfig.Mode mode : MinerConfig.Mode.values()) {
                c.mode = mode;
                for (String method : List.of("nobound", "direct", "cached")) {
                    c.useUtilityBound = !method.equals("nobound");
                    c.cacheUtilityBound = method.equals("cached");
                    List<UOPPGrowthMiner.PruningDecision> trace = new ArrayList<>();
                    MinerResult result = new UOPPGrowthMiner(series, c, trace::add).mine();
                    for (var decision : trace) {
                        output.write(String.join("\t", "P", mode.name(), method, decision.pattern().toString(),
                                Double.toString(decision.bound()), Double.toString(decision.cutoff()), Boolean.toString(decision.pruned())));
                        output.newLine();
                    }
                    var codes = result.patterns.stream().map(st -> st.pattern.toString()).collect(Collectors.joining(","));
                    output.write(String.join("\t", "R", mode.name(), method, codes));
                    output.newLine();
                }
            }
            output.write("END\t" + fields[0]);
            output.newLine();
        }
        output.flush();
    }

    private static double[] vector(String field) {
        return Arrays.stream(field.split(",")).mapToDouble(Double::parseDouble).toArray();
    }
}
