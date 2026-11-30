import React, { useEffect, useState } from "react";
import { ChevronLeft, ChevronRight, ExternalLink, HardDrive, ZoomIn, ZoomOut } from "lucide-react";

interface Props {
  documentId: number;
  title: string;
  pageCount: number | null;
  initialPage?: number;
  vaultOnline: boolean;
  sha256: string;
}

export const PdfViewer: React.FC<Props> = ({
  documentId,
  title,
  pageCount,
  initialPage = 1,
  vaultOnline,
  sha256,
}) => {
  const totalPages = Math.max(pageCount || 1, 1);
  const [page, setPage] = useState(Math.min(Math.max(initialPage, 1), totalPages));
  const [zoomPct, setZoomPct] = useState<number>(100);
  const [imgError, setImgError] = useState<string | null>(null);

  useEffect(() => {
    const target = Math.min(Math.max(initialPage || 1, 1), totalPages);
    setPage(target);
    setImgError(null);
  }, [documentId, initialPage, totalPages]);

  const pageUrl = `/api/documents/${documentId}/pages/${page}?dpi=150&h=${sha256.slice(0, 8)}`;

  return (
    <div className="flex flex-col overflow-hidden rounded-xl border border-slate-200 bg-white shadow-sm">
      {/* Toolbar */}
      <div className="flex flex-wrap items-center justify-between gap-2 border-b border-slate-200 bg-slate-50 px-4 py-2.5 text-xs">
        <div className="flex items-center gap-1.5">
          <button
            type="button"
            onClick={() => {
              setImgError(null);
              setPage((p) => Math.max(1, p - 1));
            }}
            disabled={!vaultOnline || page <= 1}
            className="rounded-md border border-slate-300 bg-white p-1 text-slate-700 hover:bg-slate-100 disabled:opacity-40"
            title="Previous page"
          >
            <ChevronLeft className="h-4 w-4" />
          </button>
          <span className="px-2 font-mono font-medium text-slate-700">
            Page {page} / {totalPages}
          </span>
          <button
            type="button"
            onClick={() => {
              setImgError(null);
              setPage((p) => Math.min(totalPages, p + 1));
            }}
            disabled={!vaultOnline || page >= totalPages}
            className="rounded-md border border-slate-300 bg-white p-1 text-slate-700 hover:bg-slate-100 disabled:opacity-40"
            title="Next page"
          >
            <ChevronRight className="h-4 w-4" />
          </button>
        </div>

        <div className="flex items-center gap-2">
          <div className="flex items-center rounded-md border border-slate-300 bg-white">
            <button
              type="button"
              onClick={() => setZoomPct((z) => Math.max(75, z - 25))}
              disabled={zoomPct <= 75}
              className="p-1 text-slate-600 hover:bg-slate-100 disabled:opacity-40"
              title="Zoom out"
            >
              <ZoomOut className="h-3.5 w-3.5" />
            </button>
            <span className="border-x border-slate-200 px-2 font-mono text-[11px] font-semibold text-slate-700">
              {zoomPct}%
            </span>
            <button
              type="button"
              onClick={() => setZoomPct((z) => Math.min(150, z + 25))}
              disabled={zoomPct >= 150}
              className="p-1 text-slate-600 hover:bg-slate-100 disabled:opacity-40"
              title="Zoom in"
            >
              <ZoomIn className="h-3.5 w-3.5" />
            </button>
          </div>

          {vaultOnline && (
            <a
              href={`/api/documents/${documentId}/file`}
              target="_blank"
              rel="noreferrer"
              className="inline-flex items-center gap-1 rounded-md border border-slate-300 bg-white px-2.5 py-1 text-[11px] font-medium text-slate-700 hover:bg-slate-100"
            >
              Open Raw PDF <ExternalLink className="h-3 w-3" />
            </a>
          )}
        </div>
      </div>

      {/* Viewer Body */}
      {!vaultOnline ? (
        <div className="flex flex-col items-center justify-center gap-2 bg-amber-50/50 p-10 text-center text-xs text-amber-900">
          <HardDrive className="h-8 w-8 text-amber-600" />
          <div className="font-semibold">PDF File Offline — External Vault Disconnected</div>
          <p className="max-w-md text-amber-800">
            Reconnect your external Document Vault to render or download the PDF pages. Cached extracted/OCR text remains readable in the <strong>Extracted / OCR Text</strong> tab.
          </p>
        </div>
      ) : imgError ? (
        <div className="p-8 text-center text-xs text-rose-700">{imgError}</div>
      ) : (
        <div className="max-h-[600px] overflow-auto bg-slate-200/70 p-4">
          <div className="mx-auto flex justify-center">
            <img
              src={pageUrl}
              alt={`${title} - Page ${page}`}
              onError={() => setImgError("Could not render PDF page from local Vault.")}
              style={{ width: `${zoomPct}%`, maxWidth: zoomPct === 100 ? "760px" : "none" }}
              className="rounded border border-slate-300 bg-white shadow-md"
            />
          </div>
        </div>
      )}
    </div>
  );
};
