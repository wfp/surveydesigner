import React from "react";
import ReactMarkdown from "react-markdown";
import remarkGfm from "remark-gfm";
import rehypeRaw from "rehype-raw";
import rehypeSanitize from "rehype-sanitize";
import { Link } from "@wfp/react";

export default function NotificationBody({ body }: { body: string }) {
  return (
    <div className="notification-content__body">
      <ReactMarkdown
        remarkPlugins={[remarkGfm]}
        // Parse existing HTML bodies before sanitizing the complete Markdown tree.
        rehypePlugins={[rehypeRaw, rehypeSanitize]}
        components={{
          a: ({ href, title, children }) => (
            <Link href={href} title={title}>
              {children}
            </Link>
          ),
        }}
      >
        {body}
      </ReactMarkdown>
    </div>
  );
}
