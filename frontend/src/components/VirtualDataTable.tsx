import React, { useMemo, useRef } from 'react';
import {
  flexRender,
  getCoreRowModel,
  useReactTable,
  type ColumnDef,
} from '@tanstack/react-table';
import { useVirtualizer } from '@tanstack/react-virtual';

interface VirtualDataTableProps {
  columns: string[];
  rows: Record<string, any>[];
  maxHeight?: number;
}

export const VirtualDataTable: React.FC<VirtualDataTableProps> = ({
  columns,
  rows,
  maxHeight = 360,
}) => {
  const parentRef = useRef<HTMLDivElement | null>(null);

  const colDefs = useMemo<ColumnDef<Record<string, any>>[]>(
    () =>
      columns.map((c) => ({
        accessorFn: (row) => row[c],
        id: c,
        header: () => <span className="whitespace-nowrap">{c}</span>,
        cell: (info) => {
          const val = info.getValue();
          if (val === null || val === undefined) return <span className="text-slate-400">—</span>;
          if (typeof val === 'number') {
            return <span className="font-mono text-xs">{Number.isInteger(val) ? val : val.toFixed(3)}</span>;
          }
          return <span className="text-xs whitespace-nowrap">{String(val)}</span>;
        },
      })),
    [columns]
  );

  const table = useReactTable({
    data: rows,
    columns: colDefs,
    getCoreRowModel: getCoreRowModel(),
  });

  const { rows: tableRows } = table.getRowModel();
  const rowVirtualizer = useVirtualizer({
    count: tableRows.length,
    getScrollElement: () => parentRef.current,
    estimateSize: () => 30,
    overscan: 12,
  });

  const virtualItems = rowVirtualizer.getVirtualItems();
  const paddingTop = virtualItems.length > 0 ? virtualItems[0].start : 0;
  const paddingBottom =
    virtualItems.length > 0
      ? rowVirtualizer.getTotalSize() - virtualItems[virtualItems.length - 1].end
      : 0;

  return (
    <div
      ref={parentRef}
      style={{ maxHeight }}
      className="overflow-auto border border-slate-200 dark:border-slate-700 rounded-md"
    >
      <table className="min-w-full border-collapse text-left text-xs">
        <thead className="sticky top-0 z-10 bg-navy-900 text-white">
          {table.getHeaderGroups().map((hg) => (
            <tr key={hg.id}>
              {hg.headers.map((header) => (
                <th key={header.id} className="px-2.5 py-2 font-semibold border-b border-slate-700">
                  {flexRender(header.column.columnDef.header, header.getContext())}
                </th>
              ))}
            </tr>
          ))}
        </thead>
        <tbody className="divide-y divide-slate-200 dark:divide-slate-800">
          {paddingTop > 0 && (
            <tr>
              <td colSpan={columns.length} style={{ height: paddingTop }} />
            </tr>
          )}
          {virtualItems.map((vi) => {
            const row = tableRows[vi.index];
            return (
              <tr
                key={row.id}
                className="hover:bg-teal-50/60 dark:hover:bg-slate-800/70 odd:bg-white even:bg-slate-50/50 dark:odd:bg-navy-900 dark:even:bg-navy-800/40"
              >
                {row.getVisibleCells().map((cell) => (
                  <td key={cell.id} className="px-2.5 py-1.5 max-w-[240px] truncate">
                    {flexRender(cell.column.columnDef.cell, cell.getContext())}
                  </td>
                ))}
              </tr>
            );
          })}
          {paddingBottom > 0 && (
            <tr>
              <td colSpan={columns.length} style={{ height: paddingBottom }} />
            </tr>
          )}
        </tbody>
      </table>
    </div>
  );
};
