/**
 * Reusable Metrics Chart Component
 * Renders time-series metric data using Recharts.
 */

import React from 'react';
import {
  LineChart, Line, XAxis, YAxis, CartesianGrid,
  Tooltip, ResponsiveContainer, Legend,
} from 'recharts';
import { format, parseISO } from 'date-fns';

interface DataPoint {
  timestamp: string;
  [key: string]: number | string;
}

interface MetricsChartProps {
  data: DataPoint[];
  metrics: { key: string; color: string; label: string }[];
  title?: string;
  unit?: string;
  height?: number;
}

const CustomTooltip = ({ active, payload, label, unit }: any) => {
  if (!active || !payload?.length) return null;
  return (
    <div className="bg-gray-900 border border-gray-700 rounded-lg p-3 text-sm shadow-lg">
      <p className="text-gray-400 mb-2 text-xs">
        {format(parseISO(label), 'HH:mm:ss')}
      </p>
      {payload.map((entry: any) => (
        <div key={entry.dataKey} className="flex items-center gap-2">
          <span className="w-2 h-2 rounded-full" style={{ backgroundColor: entry.color }} />
          <span className="text-gray-300">{entry.name}:</span>
          <span className="text-white font-medium">
            {typeof entry.value === 'number' ? entry.value.toFixed(2) : entry.value}
            {unit ? ` ${unit}` : ''}
          </span>
        </div>
      ))}
    </div>
  );
};

export const MetricsChart: React.FC<MetricsChartProps> = ({
  data,
  metrics,
  title,
  unit = '',
  height = 250,
}) => {
  return (
    <div className="bg-gray-800 border border-gray-700 rounded-xl p-5">
      {title && <p className="text-sm font-medium text-gray-300 mb-4">{title}</p>}
      <ResponsiveContainer width="100%" height={height}>
        <LineChart data={data} margin={{ top: 5, right: 10, left: 0, bottom: 5 }}>
          <CartesianGrid strokeDasharray="3 3" stroke="#374151" />
          <XAxis
            dataKey="timestamp"
            tickFormatter={(ts) => {
              try { return format(parseISO(ts), 'HH:mm'); }
              catch { return ts; }
            }}
            stroke="#6B7280"
            tick={{ fontSize: 11, fill: '#9CA3AF' }}
          />
          <YAxis
            stroke="#6B7280"
            tick={{ fontSize: 11, fill: '#9CA3AF' }}
            tickFormatter={(v) => `${v}${unit}`}
          />
          <Tooltip content={<CustomTooltip unit={unit} />} />
          <Legend
            wrapperStyle={{ fontSize: 12, color: '#9CA3AF' }}
          />
          {metrics.map(({ key, color, label }) => (
            <Line
              key={key}
              type="monotone"
              dataKey={key}
              name={label}
              stroke={color}
              strokeWidth={2}
              dot={false}
              activeDot={{ r: 4 }}
            />
          ))}
        </LineChart>
      </ResponsiveContainer>
    </div>
  );
};

export default MetricsChart;
