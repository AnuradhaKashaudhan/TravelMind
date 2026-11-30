"use client";

import {
  Bar,
  BarChart,
  CartesianGrid,
  Cell,
  Legend,
  Pie,
  PieChart,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import type { BudgetChartDatum } from "@/lib/budget";

const COLORS = ["#315b4c", "#e57c58", "#4b78a8", "#a57c36", "#8d5a91"];

export function BudgetCharts({ data }: { data: BudgetChartDatum[] }) {
  return (
    <div className="grid gap-5 lg:grid-cols-2">
      <section className="panel min-w-0">
        <h2 className="font-semibold text-ink">Allocated vs estimated</h2>
        <div className="mt-4 h-72" role="img" aria-label="Bar chart comparing allocated and estimated amounts by category">
          <ResponsiveContainer width="100%" height="100%">
            <BarChart data={data} margin={{ left: 8, right: 12, bottom: 12 }}>
              <CartesianGrid strokeDasharray="3 3" />
              <XAxis dataKey="category" />
              <YAxis />
              <Tooltip />
              <Legend />
              <Bar dataKey="allocated" fill="#315b4c" name="Allocated" />
              <Bar dataKey="estimated" fill="#e57c58" name="Estimated" />
            </BarChart>
          </ResponsiveContainer>
        </div>
      </section>
      <section className="panel min-w-0">
        <h2 className="font-semibold text-ink">Estimated category split</h2>
        <div className="mt-4 h-72" role="img" aria-label="Donut chart showing estimated budget split">
          <ResponsiveContainer width="100%" height="100%">
            <PieChart>
              <Pie data={data} dataKey="estimated" nameKey="category" innerRadius={62} outerRadius={98} paddingAngle={3}>
                {data.map((entry, index) => <Cell fill={COLORS[index % COLORS.length]} key={entry.category} />)}
              </Pie>
              <Tooltip />
              <Legend />
            </PieChart>
          </ResponsiveContainer>
        </div>
      </section>
    </div>
  );
}
