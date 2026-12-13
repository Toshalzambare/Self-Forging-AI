import React, { useState, useEffect } from 'react';
import { apiFetch } from '../../config.js';

/**
 * CitationModal Component.
 * Slides open an inspector showing the full source code/details for a clicked tool or document citation.
 */
export default function CitationModal({ isOpen, onClose, citation, toolData, attachments = [], conversationId }) {
  const [copied, setCopied] = useState(false);
  const [activeView, setActiveView] = useState('source'); // 'source' | 'schema' | 'tests'
  const [resolvedTool, setResolvedTool] = useState(null);
  const [resolvedDoc, setResolvedDoc] = useState(null);
  const [isLoading, setIsLoading] = useState(false);

  useEffect(() => {
    if (!isOpen || !citation) return;
    setActiveView('source');
    setResolvedTool(null);
    setResolvedDoc(null);

    const targetLower = (citation.target || '').toLowerCase();

    if (citation.type === 'tool') {
      const localName = (toolData?.name || toolData?.tool_name || toolData?.tool_id || '').toLowerCase();
      if (toolData?.code && (!targetLower || localName === targetLower || localName.includes(targetLower))) {
        setResolvedTool(toolData);
        return;
      }
      setIsLoading(true);
      apiFetch('/api/tools')
        .then((res) => {
          const match = (res.tools || []).find(
            (t) => t.name?.toLowerCase() === targetLower || String(t.id).toLowerCase() === targetLower
          );
          setResolvedTool(match || toolData || null);
        })
        .catch(() => setResolvedTool(toolData || null))
        .finally(() => setIsLoading(false));
    } else {
      const localDoc = (attachments || []).find(
        (a) => a.filename?.toLowerCase() === targetLower || a.filename?.toLowerCase().includes(targetLower)
      );
      if (localDoc && (localDoc.snippet || localDoc.extracted_text || localDoc.extracted_text_preview)) {
        setResolvedDoc(localDoc);
        return;
      }
      if (!conversationId) {
        setResolvedDoc(localDoc || null);
        return;
      }
      setIsLoading(true);
      apiFetch(`/api/conversations/${conversationId}/attachments`)
        .then((res) => {
          const match = (res.attachments || []).find(
            (a) => a.filename?.toLowerCase() === targetLower || a.filename?.toLowerCase().includes(targetLower)
          );
          setResolvedDoc(match || localDoc || null);
        })
        .catch(() => setResolvedDoc(localDoc || null))
        .finally(() => setIsLoading(false));
    }
  }, [isOpen, citation, toolData, attachments, conversationId]);

  if (!isOpen || !citation) return null;

  const isTool = citation.type === 'tool';
  const title = isTool ? `Tool: ${citation.target}` : `Document: ${citation.target}`;

  const toolObj = resolvedTool || toolData || {};
  const docObj = resolvedDoc || attachments?.[0] || {};

  let content = '';
  if (isLoading) {
    content = '# Fetching citation source...';
  } else if (isTool) {
    if (activeView === 'schema') {
      content = toolObj.schema ? JSON.stringify(toolObj.schema, null, 2) : '{}';
    } else if (activeView === 'tests') {
      content = toolObj.tests_code || toolObj.tests || '# No test suite stored for this tool.';
    } else {
      content = toolObj.code || `# Tool '${citation.target}' could not be loaded locally.`;
    }
  } else {
    content =
      docObj.snippet ||
      docObj.extracted_text ||
      docObj.extracted_text_preview ||
      `No text excerpt cached for document '${citation.target}'.`;
  }

  const handleCopy = () => {
    navigator.clipboard.writeText(content);
    setCopied(true);
    setTimeout(() => setCopied(false), 2000);
  };

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center p-4 bg-black/70 backdrop-blur-sm animate-fadeIn" onClick={onClose}>
      <div className="w-full max-w-2xl bg-slate-900 border border-slate-800 rounded-2xl shadow-2xl overflow-hidden flex flex-col max-h-[85vh]" onClick={(e) => e.stopPropagation()}>
        {/* Header */}
        <div className="p-4 border-b border-slate-800 flex items-center justify-between bg-slate-950/50">
          <div className="flex items-center space-x-2.5">
            <div
              className={`w-8 h-8 rounded-lg flex items-center justify-center border ${
                isTool
                  ? 'bg-indigo-500/10 text-indigo-400 border-indigo-500/20'
                  : 'bg-emerald-500/10 text-emerald-400 border-emerald-500/20'
              }`}
            >
              <span className="material-symbols-outlined text-[18px]">
                {isTool ? 'construction' : 'description'}
              </span>
            </div>
            <div>
              <h3 className="text-sm font-semibold text-slate-100">{title}</h3>
              <p className="text-[11px] text-slate-400 font-mono">
                {isTool ? (toolObj.description || 'Dynamically Verified Tool') : 'Attached Conversation Document'}
              </p>
            </div>
          </div>

          <div className="flex items-center space-x-1.5">
            <button
              type="button"
              onClick={handleCopy}
              className="flex items-center space-x-1 px-2.5 py-1 rounded-lg text-xs font-mono text-slate-300 hover:text-white bg-slate-800 hover:bg-slate-700 transition"
              title="Copy content"
            >
              <span className="material-symbols-outlined text-[14px]">
                {copied ? 'check' : 'content_copy'}
              </span>
              <span>{copied ? 'Copied' : 'Copy'}</span>
            </button>
            <button
              type="button"
              onClick={onClose}
              className="p-1.5 rounded-lg text-slate-400 hover:text-white hover:bg-slate-800 transition"
              title="Close inspector"
            >
              <span className="material-symbols-outlined text-[18px]">close</span>
            </button>
          </div>
        </div>

        {/* Sub-view tabs for tool inspection */}
        {isTool && (
          <div className="flex items-center space-x-2 px-4 py-2 bg-slate-950/80 border-b border-slate-800 text-xs">
            {[
              { id: 'source', label: 'Python Source' },
              { id: 'schema', label: 'JSON Schema' },
              { id: 'tests', label: 'Pytest Suite' },
            ].map((t) => (
              <button
                key={t.id}
                type="button"
                onClick={() => setActiveView(t.id)}
                className={`px-2.5 py-1 rounded-md font-medium transition ${
                  activeView === t.id
                    ? 'bg-indigo-500/20 text-indigo-300 border border-indigo-500/30'
                    : 'text-slate-400 hover:text-slate-200 hover:bg-slate-800/50'
                }`}
              >
                {t.label}
              </button>
            ))}
          </div>
        )}

        {/* Content Body */}
        <div className="flex-1 overflow-auto p-4 custom-scrollbar bg-slate-950 text-xs">
          <pre className="font-mono text-slate-300 leading-relaxed whitespace-pre-wrap select-text">
            <code>{content}</code>
          </pre>
        </div>

        {/* Footer */}
        <div className="p-3 bg-slate-950/80 border-t border-slate-800/80 flex items-center justify-between text-[11px] text-slate-500 font-mono">
          <span>Inspection Target: {citation.target}</span>
          <span>Click outside to close</span>
        </div>
      </div>
    </div>
  );
}
