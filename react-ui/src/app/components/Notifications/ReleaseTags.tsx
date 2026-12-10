import React from "react";
import { Tag } from "@wfp/react";
import { ReleaseTag } from "../../utils/notifications";

export default function ReleaseTags({ tags = [] }: { tags?: ReleaseTag[] }) {
  if (!tags.length) return null;
  return (
    <div className="release-tags">
      {tags.map((tag) => (
        <Tag key={tag.id} type="info">
          {tag.name}
        </Tag>
      ))}
    </div>
  );
}
