import React, { useState } from 'react';
import { downloadAuthenticatedFile } from '../../utils/api.js';

function formatBytes(bytes) {
  if (!bytes && bytes !== 0) return '';
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`;
  return `${(bytes / (1024 * 1024)).toFixed(2)} MB`;
}

function pickFileIcon(filename = '') {
  const ext = filename.split('.').pop()?.toLowerCase();
  if (ext === 'csv' || ext === 'tsv' || ext === 'xlsx') return 'table_chart';
  if (ext === 'json') return 'data_object';
  if (ext === 'py' || ext === 'js' || ext === 'html' || ext === 'svg') return 'code';
  if (ext === 'pdf') return 'picture_as_pdf';
  return 'description';
}

const GeneratedFileCard = ({ file, conversationId }) => {
  const [downloading, setDownloading] = useState(false);
  const [error, setError] = useState('');

  if (!file || !file.filename) return null;

  const downloadPath =
    file.download_url ||
    (conversationId && file.id ? `/api/conversations/${conversationId}/files/${file.id}/download` : '');

  const handleDownload = async () => {
    if (!downloadPath || downloading) return;
    setDownloading(true);
    setError('');
    try {
      await downloadAuthenticatedFile(downloadPath, file.filename);
    } catch (err) {
      setError(err.message || 'Download failed');
    } finally {
      setDownloading(false);
    }
  };

  return (
    <div className="mt-3 flex items-center justify-between gap-3 px-3.5 py-2.5 rounded-xl bg-slate-950/80 border border-indigo-500/30 shadow-sm">
      <div className="flex items-center space-x-2.5 min-w-0">
        <div className="w-8 h-8 rounded-lg bg-indigo-500/15 text-indigo-300 border border-indigo-500/25 flex items-center justify-center shrink-0">
          <span className="material-symbols-outlined text-[18px]">{pickFileIcon(file.filename)}</span>
        </div>
        <div className="min-w-0">
          <p className="text-xs font-semibold text-slate-100 truncate">{file.filename}</p>
          <p className="text-[11px] font-mono text-slate-400">
            {formatBytes(file.size_bytes)} {file.content_type ? `• ${file.content_type.split(';')[0]}` : ''}
          </p>
          {error && <p className="text-[10px] text-rose-400">{error}</p>}
        </div>
      </div>

      <button
        type="button"
        onClick={handleDownload}
        disabled={!downloadPath || downloading}
        className="px-3 py-1.5 rounded-lg bg-indigo-600 hover:bg-indigo-500 disabled:opacity-50 text-white text-xs font-semibold flex items-center space-x-1.5 transition shrink-0 shadow-sm"
      >
        <span className={`material-symbols-outlined text-[15px] ${downloading ? 'animate-spin' : ''}`}>
          {downloading ? 'sync' : 'download'}
        </span>
        <span>{downloading ? 'Saving...' : 'Download'}</span>
      </button>
    </div>
  );
};

export default GeneratedFileCard;
