// The window where an administrator sets a project's tags (PUT /projects/<id>/tags; projects/listing.py checks them
// again): chips with a remove button, a field to add one (Enter adds it), at most PROJECT_TAGS_MAX.

import { useQueryClient } from "@tanstack/react-query";
import { X } from "lucide-react";
import { useId, useState } from "react";
import { api, errorText } from "@/api/client";
import { keys } from "@/api/queries";
import type { Project } from "@/api/types";
import { Button } from "@/components/app/basics";
import { Modal, useToast } from "@/components/app/overlay";
import { Input } from "@/components/ui/input";
import { useT } from "@/i18n";
import words from "@/i18n/project-cards";
import { pathPart } from "@/lib/path-part";

/** The same rule as the server: 1 to 24 letters, digits, spaces, - or _, starting with a letter or digit. */
export const TAG_RE = /^[\p{L}\p{N}_][\p{L}\p{N}_ -]{0,23}$/u;

export const cleanTag = (value: string) => value.normalize("NFKC").split(/\s+/).filter(Boolean).join(" ");

export function TagsEditor({ project, max, onClose }: { project: Project; max: number; onClose: () => void }) {
  const all = useT(words);
  const t = all.tags;
  const toast = useToast();
  const client = useQueryClient();
  const id = useId();
  const [tags, setTags] = useState<string[]>(project.tags ?? []);
  const [draft, setDraft] = useState("");
  const [problem, setProblem] = useState<string | null>(null);
  const [saving, setSaving] = useState(false);

  const add = () => {
    const tag = cleanTag(draft);
    if (!tag) return;
    if (!TAG_RE.test(tag)) return setProblem(t.badTag);
    if (tags.some((x) => x.toLocaleLowerCase() === tag.toLocaleLowerCase())) return setDraft("");
    if (tags.length >= max) return setProblem(t.tooMany(max));
    setTags([...tags, tag]);
    setDraft("");
    setProblem(null);
  };

  const save = async () => {
    setSaving(true);
    try {
      await api.put(`/projects/${pathPart(project.id)}/tags`, { tags });
      await client.invalidateQueries({ queryKey: keys.projects });
      toast("success", t.saved);
      onClose();
    } catch (error) {
      setProblem(errorText(error));
      toast("error", t.notSaved, errorText(error));
    } finally {
      setSaving(false);
    }
  };

  return (
    <Modal
      title={t.title(project.name)}
      description={t.text(max)}
      onClose={onClose}
      footer={
        <>
          <Button variant="ghost" onClick={onClose} disabled={saving}>
            {all.actions.cancel}
          </Button>
          <Button variant="primary" loading={saving} onClick={() => void save()}>
            {t.save}
          </Button>
        </>
      }
    >
      <div className="stack">
        {tags.length ? (
          <ul className="pl-tags pl-tags-edit" aria-label={t.label}>
            {tags.map((tag) => (
              <li key={tag} className="pl-tag">
                <bdi>{tag}</bdi>
                <button type="button" aria-label={t.remove(tag)} onClick={() => setTags(tags.filter((x) => x !== tag))}>
                  <X aria-hidden />
                </button>
              </li>
            ))}
          </ul>
        ) : (
          <p className="small muted">{t.none}</p>
        )}
        <label htmlFor={id} className="small">
          {t.add}
        </label>
        <div className="row">
          <Input
            id={id}
            dir="auto"
            maxLength={24}
            value={draft}
            aria-invalid={problem ? true : undefined}
            aria-describedby={problem ? `${id}-problem` : undefined}
            onChange={(e) => {
              setDraft(e.target.value);
              setProblem(null);
            }}
            onKeyDown={(e) => {
              if (e.key === "Enter") {
                e.preventDefault();
                add();
              }
            }}
          />
          <Button onClick={add} disabled={!draft.trim()}>
            {t.addButton}
          </Button>
        </div>
        {problem && (
          <p id={`${id}-problem`} className="small field-error" role="alert">
            {problem}
          </p>
        )}
      </div>
    </Modal>
  );
}
