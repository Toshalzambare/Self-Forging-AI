import React from 'react';
import ReactMarkdown from 'react-markdown';
import remarkGfm from 'remark-gfm';
import CitationBadge from './CitationBadge.jsx';

const CITATION_REGEX = /(\[\[(tool|doc):([^\]]+)\]\]|\[(Tool|Doc):\s*([^\]]+)\])/gi;
const CITE_PREFIX = 'sfa-cite://';

/**
 * Replace [[tool:x]] / [[doc:y]] outside fenced code blocks with safe sfa-cite:// links
 * so CitationBadge pills render cleanly even inside Markdown tables, bold text, and lists.
 */
function preprocessCitations(content) {
  const segments = content.split(/(```[\s\S]*?```)/g);
  return segments
    .map((seg, idx) => {
      if (idx % 2 === 1) return seg; // Preserve fenced code blocks literally
      return seg.replace(CITATION_REGEX, (_full, _m, t1, v1, t2, v2) => {
        const type = (t1 || t2 || 'tool').toLowerCase();
        const target = (v1 || v2 || '').trim();
        return `[${target}](${CITE_PREFIX}${type}/${encodeURIComponent(target)})`;
      });
    })
    .join('');
}

function safeUrlTransform(url) {
  if (!url) return '';
  if (url.startsWith(CITE_PREFIX) || /^(https?:|mailto:|#)/i.test(url)) return url;
  return '';
}

export function renderContentWithCitations(content, onCitationClick) {
  if (!content || typeof content !== 'string') return content || '';

  const prepared = preprocessCitations(content);
  const components = {
    p: ({ children }) => <p className="mb-2.5 last:mb-0 leading-relaxed">{children}</p>,
    h1: ({ children }) => <h1 className="text-base sm:text-lg font-bold text-white mt-3 mb-2">{children}</h1>,
    h2: ({ children }) => <h2 className="text-sm sm:text-base font-semibold text-white mt-3 mb-1.5">{children}</h2>,
    h3: ({ children }) => <h3 className="text-xs sm:text-sm font-semibold text-slate-100 mt-2.5 mb-1">{children}</h3>,
    strong: ({ children }) => <strong className="font-semibold text-white">{children}</strong>,
    em: ({ children }) => <em className="italic text-slate-200">{children}</em>,
    ul: ({ children }) => <ul className="list-disc pl-5 space-y-1 my-2 text-slate-200">{children}</ul>,
    ol: ({ children }) => <ol className="list-decimal pl-5 space-y-1 my-2 text-slate-200">{children}</ol>,
    li: ({ children }) => <li className="leading-relaxed">{children}</li>,
    blockquote: ({ children }) => (
      <blockquote className="border-l-2 border-indigo-400/60 pl-3 my-2 text-slate-300 italic">{children}</blockquote>
    ),
    hr: () => <hr className="my-3 border-slate-700/60" />,
    table: ({ children }) => (
      <div className="my-3 overflow-x-auto rounded-xl border border-slate-700/70 bg-slate-950/50 shadow-inner">
        <table className="w-full text-left text-xs border-collapse">{children}</table>
      </div>
    ),
    thead: ({ children }) => (
      <thead className="bg-slate-800/90 text-slate-200 text-[11px] uppercase tracking-wider">{children}</thead>
    ),
    tbody: ({ children }) => <tbody className="divide-y divide-slate-800/70">{children}</tbody>,
    tr: ({ children }) => <tr className="even:bg-slate-900/40 hover:bg-slate-800/35 transition-colors">{children}</tr>,
    th: ({ children }) => (
      <th className="px-3.5 py-2.5 font-semibold text-slate-100 border-b border-slate-700/80 whitespace-nowrap">
        {children}
      </th>
    ),
    td: ({ children }) => <td className="px-3.5 py-2 text-slate-200 align-top">{children}</td>,
    pre: ({ children }) => (
      <pre className="my-2.5 p-3 rounded-xl bg-slate-950 border border-slate-800 text-xs font-mono text-slate-200 overflow-x-auto custom-scrollbar">
        {children}
      </pre>
    ),
    code: ({ className, children }) => {
      const isBlock = Boolean(className && className.startsWith('language-'));
      if (isBlock) return <code className={className}>{children}</code>;
      return (
        <code className="px-1.5 py-0.5 rounded bg-slate-800/90 text-indigo-300 font-mono text-[0.88em]">
          {children}
        </code>
      );
    },
    a: ({ href, children }) => {
      if (href && href.startsWith(CITE_PREFIX)) {
        const rest = href.slice(CITE_PREFIX.length);
        const slashIdx = rest.indexOf('/');
        const type = slashIdx > -1 ? rest.slice(0, slashIdx) : 'tool';
        const target = decodeURIComponent(slashIdx > -1 ? rest.slice(slashIdx + 1) : rest);
        return <CitationBadge type={type} target={target} onClick={onCitationClick} />;
      }
      return (
        <a
          href={href}
          target="_blank"
          rel="noopener noreferrer"
          className="text-indigo-400 underline hover:text-indigo-300 break-all"
        >
          {children}
        </a>
      );
    },
  };

  return (
    <ReactMarkdown remarkPlugins={[remarkGfm]} urlTransform={safeUrlTransform} components={components}>
      {prepared}
    </ReactMarkdown>
  );
}
