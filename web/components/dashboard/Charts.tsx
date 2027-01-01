import type { ReactNode } from "react";
import {
  Bar,
  BarChart,
  type BarShapeProps,
  BarStack,
  CartesianGrid,
  LabelList,
  Rectangle,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";

/** One part of each bar, such as the tokens that the AI read. */
export type Part = { key: string; name: string; colour: string };
export type Row = { name: string; colour?: string } & Record<string, string | number | undefined>;
type Show = (value: number) => string;
export type ChartProps = { rows: Row[]; parts: Part[]; show: Show };

const TEXT = { fill: "var(--quiet)", fontSize: 13 };
const AXIS = { stroke: "var(--axis)" };
const ROW_HEIGHT = 36;
const LETTER_WIDTH = 7.5; // of the numbers beside the bars

type FigureProps = {
  title: string;
  help?: string;
  empty: string;
  rows: Row[];
  first: string; // the name of the first column of the table
  columns: [string, (row: Row) => ReactNode][];
  more?: [string, string][]; // the last lines of the table, which are not in the chart
  children: ReactNode;
};

/** A chart with a title that says what it shows, and the same numbers as a table. Without data it says what is missing. */
export function Figure({ title, help, empty, rows, first, columns, more, children }: FigureProps) {
  return (
    <figure>
      <h3>{title}</h3>
      {help && <p className="help">{help}</p>}
      {!rows.length && <p className="empty">{empty}</p>}
      {!!rows.length && (
        <>
          {children}
          <details>
            <summary>
              Show as a table<span className="hidden">: {title}</span>
            </summary>
            <table>
              <thead>
                <tr>
                  {[first, ...columns.map(([name]) => name)].map((name) => (
                    <th key={name} scope="col">
                      {name}
                    </th>
                  ))}
                </tr>
              </thead>
              <tbody>
                {rows.map((row) => (
                  <tr key={row.name}>
                    <th scope="row">{row.name}</th>
                    {columns.map(([name, value]) => (
                      <td key={name}>{value(row)}</td>
                    ))}
                  </tr>
                ))}
              </tbody>
              {more && (
                <tfoot>
                  {more.map(([name, value]) => (
                    <tr key={name}>
                      <th scope="row">{name}</th>
                      <td>{value}</td>
                    </tr>
                  ))}
                </tfoot>
              )}
            </table>
          </details>
        </>
      )}
    </figure>
  );
}

/** One bar per row, with the value at its end. "most" is the value of a bar over the whole width. */
export function Bars({ rows, parts, show, most }: ChartProps & { most?: number }) {
  const total = (row: Row) => parts.reduce((sum, { key }) => sum + Number(row[key]), 0);
  const longest = Math.max(...rows.map((row) => show(total(row)).length));
  return (
    <>
      <Legend parts={parts} />
      <BarChart
        responsive
        className="chart"
        style={{ height: rows.length * ROW_HEIGHT + 8 }}
        layout="vertical"
        data={rows.map((row) => ({ ...row, total: total(row) }))}
        margin={{ top: 4, right: longest * LETTER_WIDTH + 12, bottom: 4, left: 0 }}
      >
        <XAxis type="number" hide domain={[0, most ?? "dataMax"]} />
        <YAxis type="category" dataKey="name" width="auto" interval={0} tick={TEXT} tickLine={false} axisLine={AXIS} />
        {tooltip(show)}
        <BarStack radius={[0, 4, 4, 0]}>
          {parts.map(({ key, name, colour }) => (
            <Bar key={key} dataKey={key} name={name} fill={colour} shape={rectangle} barSize={18} isAnimationActive={false}>
              {key === parts.at(-1)!.key && (
                <LabelList dataKey="total" position="right" fill="var(--navy)" fontSize={13} formatter={(value) => show(Number(value))} />
              )}
            </Bar>
          ))}
        </BarStack>
      </BarChart>
    </>
  );
}

/** One column per day. */
export function Days({ rows, parts, show }: ChartProps) {
  return (
    <>
      <Legend parts={parts} />
      <BarChart responsive className="chart" style={{ height: 240 }} data={rows} margin={{ top: 8, right: 8, bottom: 0, left: 0 }}>
        <CartesianGrid vertical={false} stroke="var(--line)" />
        <XAxis dataKey="name" tick={TEXT} tickLine={false} axisLine={AXIS} minTickGap={16} />
        <YAxis width="auto" tick={TEXT} tickLine={false} axisLine={false} tickFormatter={show} />
        {tooltip(show)}
        <BarStack radius={[4, 4, 0, 0]}>
          {parts.map(({ key, name, colour }) => (
            <Bar key={key} dataKey={key} name={name} fill={colour} maxBarSize={24} isAnimationActive={false} />
          ))}
        </BarStack>
      </BarChart>
    </>
  );
}

/** A row can have its own colour. Recharts also leaves out the number of a bar with the value 0, unless it has a shape. */
function rectangle(bar: BarShapeProps) {
  return <Rectangle {...bar} fill={bar.payload.colour ?? bar.fill} />;
}

function Legend({ parts }: { parts: Part[] }) {
  if (parts.length < 2) return null;
  return (
    <ul className="legend">
      {parts.map(({ key, name, colour }) => (
        <li key={key}>
          <i style={{ background: colour }} />
          {name}
        </li>
      ))}
    </ul>
  );
}

function tooltip(show: Show) {
  return (
    <Tooltip
      formatter={(value) => show(Number(value))}
      cursor={{ fill: "var(--page)" }}
      itemStyle={{ color: "var(--navy)", padding: 0 }}
      contentStyle={{ border: "1px solid var(--line)", borderRadius: 10, fontSize: 13 }}
      isAnimationActive={false}
    />
  );
}
