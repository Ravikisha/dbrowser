import { Download, Copy } from "lucide-react";
import { Button } from "@/components/ui/button";
import type { ExtractData } from "@/lib/api";

export function DataTable({ data, csvHref }: { data: ExtractData; csvHref?: string }) {
  if (data.error) return <div className="mt-2 text-[12px] text-model">Extraction failed: {data.error}</div>;
  if (!data.columns?.length) return null;
  const csvUrl = csvHref ?? URL.createObjectURL(new Blob([data.csv ?? ""], { type: "text/csv" }));
  return (
    <div className="mt-2">
      <div className="max-h-56 overflow-auto rounded-lg border border-line">
        <table className="w-full border-collapse text-[12px]">
          <thead className="sticky top-0 bg-paper">
            <tr>{data.columns.map((c) => <th key={c} className="px-2 py-1 text-left font-semibold text-ink-2">{c}</th>)}</tr>
          </thead>
          <tbody>
            {data.rows.slice(0, 100).map((r, i) => (
              <tr key={i} className="border-t border-line">
                {data.columns.map((c) => <td key={c} className="px-2 py-1 align-top text-ink">{r[c]}</td>)}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <div className="mt-1.5 flex items-center gap-1">
        <span className="tnum mr-auto text-[11.5px] text-ink-3">{data.rows.length} rows</span>
        <a href={csvUrl} download="dbrowser.csv"><Button size="sm" variant="ghost"><Download />CSV</Button></a>
        <Button size="sm" variant="ghost" onClick={() => navigator.clipboard.writeText(JSON.stringify(data.rows, null, 1))}><Copy />Copy JSON</Button>
      </div>
    </div>
  );
}
