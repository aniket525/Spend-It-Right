import React from "react";
import ReactMarkdown from "react-markdown";
import remarkGfm from "remark-gfm";
import rehypeSanitize from "rehype-sanitize";

interface MarkdownMessageProps {
  content: string;
}

export const MarkdownMessage: React.FC<MarkdownMessageProps> = ({ content }) => {
  return (
    <div className="prose-sm max-w-none break-words text-xs leading-relaxed text-slate-700">
      <ReactMarkdown
        remarkPlugins={[remarkGfm]}
        rehypePlugins={[rehypeSanitize]}
        components={{
          h1: ({ children }) => <h1 className="mb-1.5 mt-2 text-sm font-bold text-slate-900">{children}</h1>,
          h2: ({ children }) => <h2 className="mb-1.5 mt-2 text-sm font-bold text-slate-900">{children}</h2>,
          h3: ({ children }) => <h3 className="mb-1 mt-2 text-xs font-bold uppercase tracking-wide text-rose-600">{children}</h3>,
          p: ({ children }) => <p className="mb-1.5 last:mb-0">{children}</p>,
          strong: ({ children }) => <strong className="font-bold text-slate-900">{children}</strong>,
          em: ({ children }) => <em className="italic text-slate-600">{children}</em>,
          ul: ({ children }) => <ul className="mb-1.5 ml-4 list-disc space-y-0.5">{children}</ul>,
          ol: ({ children }) => <ol className="mb-1.5 ml-4 list-decimal space-y-0.5">{children}</ol>,
          li: ({ children }) => <li className="pl-0.5">{children}</li>,
          a: ({ href, children }) => {
            const safe = href && /^(https?:|mailto:)/i.test(href) ? href : "#";
            return (
              <a href={safe} target="_blank" rel="noopener noreferrer" className="font-medium text-cyan-700 underline hover:text-cyan-900">
                {children}
              </a>
            );
          },
          code: ({ children, className }) =>
            className ? (
              <code className="block overflow-x-auto rounded-lg bg-slate-900 p-2 font-mono text-[11px] text-slate-100">{children}</code>
            ) : (
              <code className="rounded bg-slate-200/70 px-1 py-0.5 font-mono text-[11px] text-slate-800">{children}</code>
            ),
          table: ({ children }) => (
            <div className="my-2 overflow-x-auto rounded-lg border border-slate-200">
              <table className="w-full border-collapse text-left text-[11px]">{children}</table>
            </div>
          ),
          thead: ({ children }) => <thead className="bg-slate-100 text-slate-700">{children}</thead>,
          th: ({ children }) => <th className="border-b border-slate-200 px-2 py-1 font-semibold">{children}</th>,
          td: ({ children }) => <td className="border-b border-slate-100 px-2 py-1">{children}</td>,
        }}
      >
        {content}
      </ReactMarkdown>
    </div>
  );
};
