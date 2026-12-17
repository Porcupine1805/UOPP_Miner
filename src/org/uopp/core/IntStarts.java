package org.uopp.core;

import java.util.AbstractList;
import java.util.Arrays;
import java.util.List;
import java.util.RandomAccess;

/** Compact occurrence list. Frozen lists can safely be shared by scored candidates. */
final class IntStarts extends AbstractList<Integer> implements RandomAccess {
    private int[] data = new int[16];
    private int size;
    private boolean frozen;
    @Override public int size() { return size; }
    @Override public Integer get(int index) {
        if (index < 0 || index >= size) throw new IndexOutOfBoundsException(index);
        return data[index];
    }
    @Override public boolean add(Integer value) { addInt(value); return true; }
    void addInt(int value) {
        if (frozen) throw new UnsupportedOperationException("frozen occurrence list");
        if (size == data.length) data = Arrays.copyOf(data, size + (size >> 1) + 1);
        data[size++] = value;
    }
    IntStarts freeze() { frozen = true; return this; }
    static List<Integer> snapshot(List<Integer> starts) {
        if (starts instanceof IntStarts compact && compact.frozen) return compact;
        IntStarts copy = new IntStarts();
        copy.data = new int[starts.size()];
        for (int s : starts) copy.data[copy.size++] = s;
        return copy.freeze();
    }
}
