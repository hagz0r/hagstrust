import {
  Area,
  AreaChart,
  Bar,
  BarChart,
  CartesianGrid,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import type { ActivityPoint } from "@/api/types";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";

type ActivityChartsProps = {
  activity: ActivityPoint[];
};

export function ActivityCharts({ activity }: ActivityChartsProps) {
  return (
    <section className="grid gap-6 xl:grid-cols-2">
      <Card>
        <CardHeader>
          <CardTitle>Fingerprint activity</CardTitle>
          <CardDescription>Indexed player profiles and active accounts by day.</CardDescription>
        </CardHeader>
        <CardContent>
          <div className="h-[330px]">
            <ResponsiveContainer height="100%" width="100%">
              <AreaChart data={activity} margin={{ left: 0, right: 8, top: 8 }}>
                <defs>
                  <linearGradient id="fingerprintFill" x1="0" x2="0" y1="0" y2="1">
                    <stop offset="5%" stopColor="#2148ff" stopOpacity={0.52} />
                    <stop offset="95%" stopColor="#2148ff" stopOpacity={0.02} />
                  </linearGradient>
                </defs>
                <CartesianGrid className="chart-grid" vertical={false} />
                <XAxis
                  axisLine={false}
                  dataKey="day"
                  minTickGap={18}
                  tick={{ fill: "hsl(var(--muted-foreground))", fontSize: 12 }}
                  tickLine={false}
                />
                <YAxis
                  axisLine={false}
                  tick={{ fill: "hsl(var(--muted-foreground))", fontSize: 12 }}
                  tickLine={false}
                />
                <Tooltip />
                <Area
                  dataKey="accounts"
                  fill="rgba(120, 120, 130, 0.18)"
                  stroke="#6f717a"
                  strokeWidth={2}
                  type="monotone"
                />
                <Area
                  dataKey="fingerprints"
                  fill="url(#fingerprintFill)"
                  stroke="#2148ff"
                  strokeWidth={2}
                  type="monotone"
                />
              </AreaChart>
            </ResponsiveContainer>
          </div>
        </CardContent>
      </Card>

      <Card>
        <CardHeader>
          <CardTitle>Review candidates and feedback</CardTitle>
          <CardDescription>New linked-account candidates and partner decisions.</CardDescription>
        </CardHeader>
        <CardContent>
          <div className="h-[330px]">
            <ResponsiveContainer height="100%" width="100%">
              <BarChart data={activity} margin={{ left: 0, right: 8, top: 8 }}>
                <CartesianGrid className="chart-grid" vertical={false} />
                <XAxis
                  axisLine={false}
                  dataKey="day"
                  minTickGap={18}
                  tick={{ fill: "hsl(var(--muted-foreground))", fontSize: 12 }}
                  tickLine={false}
                />
                <YAxis
                  axisLine={false}
                  tick={{ fill: "hsl(var(--muted-foreground))", fontSize: 12 }}
                  tickLine={false}
                />
                <Tooltip />
                <Bar dataKey="candidates" fill="#2148ff" radius={[4, 4, 0, 0]} />
                <Bar dataKey="feedback" fill="#66656d" radius={[4, 4, 0, 0]} />
              </BarChart>
            </ResponsiveContainer>
          </div>
        </CardContent>
      </Card>
    </section>
  );
}
