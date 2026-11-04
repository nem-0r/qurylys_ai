"use client";
import { useI18n } from "../i18n-provider";
import { Dialog as Primitive } from "radix-ui";
import { X } from "lucide-react";
export const Dialog = Primitive.Root;
export const DialogTrigger = Primitive.Trigger;
export function DialogContent({
  title,
  description,
  children,
}: {
  title: string;
  description?: string;
  children: React.ReactNode;
}) {
  const { t } = useI18n();
  return (
    <Primitive.Portal>
      <Primitive.Overlay className="dialog-overlay" />
      <Primitive.Content className="dialog-content">
        <Primitive.Title className="dialog-title">{title}</Primitive.Title>
        {description && (
          <Primitive.Description className="muted">
            {description}
          </Primitive.Description>
        )}
        <Primitive.Close
          className="dialog-close button button-ghost"
          aria-label={t.common.close}
        >
          <X size={18} />
        </Primitive.Close>
        {children}
      </Primitive.Content>
    </Primitive.Portal>
  );
}
