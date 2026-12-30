"use client";

import { useEffect, useRef } from "react";
import {
  CandlestickSeries, ColorType, HistogramSeries, LineSeries, createChart, type IChartApi, type Time,
} from "lightweight-charts";
import type { Candle, EquityPoint } from "@/lib/api";

function cssVar(name: string) {
  return getComputedStyle(document.documentElement).getPropertyValue(name).trim();
}

function baseChart(el: HTMLElement, height: number): IChartApi {
  return createChart(el, {
    height,
    autoSize: true,
    layout: { background: { type: ColorType.Solid, color: "transparent" }, textColor: cssVar("--muted"), fontFamily: "var(--font-jetbrains)" },
    grid: { vertLines: { color: cssVar("--border") }, horzLines: { color: cssVar("--border") } },
    rightPriceScale: { borderColor: cssVar("--border") },
    timeScale: { borderColor: cssVar("--border") },
    crosshair: { mode: 1 },
  });
}

export function CandleChart({ candles, height = 380 }: { candles: Candle[]; height?: number }) {
  const ref = useRef<HTMLDivElement>(null);
  useEffect(() => {
    if (!ref.current || !candles.length) return;
    const chart = baseChart(ref.current, height);
    const up = cssVar("--up"), down = cssVar("--down");
    const cs = chart.addSeries(CandlestickSeries, { upColor: up, downColor: down, borderVisible: false, wickUpColor: up, wickDownColor: down });
    cs.setData(candles.map((c) => ({ time: c.t as Time, open: c.o, high: c.h, low: c.l, close: c.c })));
    const lines: [keyof Candle, string][] = [["sma20", "#f0b429"], ["sma50", "#4c8dff"], ["sma200", "#a970ff"]];
    for (const [k, color] of lines) {
      const s = chart.addSeries(LineSeries, { color, lineWidth: 1, priceLineVisible: false, lastValueVisible: false });
      s.setData(candles.filter((c) => c[k] != null).map((c) => ({ time: c.t as Time, value: c[k] as number })));
    }
    const vol = chart.addSeries(HistogramSeries, { priceScaleId: "vol", priceFormat: { type: "volume" }, lastValueVisible: false, priceLineVisible: false });
    chart.priceScale("vol").applyOptions({ scaleMargins: { top: 0.82, bottom: 0 } });
    vol.setData(candles.map((c) => ({ time: c.t as Time, value: c.v, color: c.c >= c.o ? up + "55" : down + "55" })));
    chart.timeScale().fitContent();
    return () => chart.remove();
  }, [candles, height]);
  return <div ref={ref} className="w-full" style={{ height }} />;
}

export function EquityChart({ points, height = 220 }: { points: EquityPoint[]; height?: number }) {
  const ref = useRef<HTMLDivElement>(null);
  useEffect(() => {
    if (!ref.current || points.length < 1) return;
    const chart = baseChart(ref.current, height);
    // One point per day (last snapshot of the day).
    const byDay = new Map<string, EquityPoint>();
    for (const p of points) byDay.set(p.ts.slice(0, 10), p);
    const days = [...byDay.entries()];
    const eq = chart.addSeries(LineSeries, { color: cssVar("--accent"), lineWidth: 2, title: "Portfolio" });
    eq.setData(days.map(([d, p]) => ({ time: d as Time, value: p.equity })));
    const first = days.find(([, p]) => p.benchmark != null)?.[1];
    if (first?.benchmark) {
      const bench = chart.addSeries(LineSeries, { color: cssVar("--muted"), lineWidth: 1, lineStyle: 2, title: "IHSG (scaled)" });
      bench.setData(days.filter(([, p]) => p.benchmark != null)
        .map(([d, p]) => ({ time: d as Time, value: (p.benchmark! / first.benchmark!) * first.equity })));
    }
    chart.timeScale().fitContent();
    return () => chart.remove();
  }, [points, height]);
  if (points.length < 1)
    return <div className="flex items-center justify-center text-sm text-muted" style={{ height }}>Equity history appears after the first daily close snapshot (16:20 WIB).</div>;
  return <div ref={ref} className="w-full" style={{ height }} />;
}
