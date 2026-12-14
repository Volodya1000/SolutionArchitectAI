import { useRef, type ReactNode } from 'react';
import { CircleHelp, Code } from 'lucide-react';
import { Button } from '../button';
import { DiagramDownloads, DiagramSource } from './diagram-source';

export function DiagramHelp({
  children,
  onOpen,
  onReturn,
}: {
  children: ReactNode;
  onOpen: () => void;
  onReturn: () => void;
}) {
  const dialog = useRef<HTMLDialogElement>(null);
  const trigger = useRef<HTMLButtonElement>(null);
  return (
    <>
      <Button
        ref={trigger}
        className="diagram-help-trigger"
        variant="ghost"
        onClick={() => {
          onOpen();
          dialog.current?.showModal();
        }}
      >
        <CircleHelp size={16} aria-hidden="true" /> Как читать схему
      </Button>
      <dialog
        ref={dialog}
        className="diagram-help-dialog"
        aria-label="Как читать схему"
        onClose={() => {
          trigger.current?.focus({ preventScroll: true });
          onReturn();
        }}
      >
        <h2>Как читать схему</h2>
        {children}
        <Button variant="outline" onClick={() => dialog.current?.close()}>
          Вернуться к схеме
        </Button>
      </dialog>
    </>
  );
}

export function DiagramCode(props: { puml: string; pumlHref: string; svgHref: string }) {
  const dialog = useRef<HTMLDialogElement>(null);
  const trigger = useRef<HTMLButtonElement>(null);
  return (
    <>
      <Button ref={trigger} variant="outline" onClick={() => dialog.current?.showModal()}>
        <Code size={16} aria-hidden="true" /> Код PlantUML
      </Button>
      <dialog
        ref={dialog}
        className="diagram-help-dialog diagram-code-dialog"
        aria-label="Код PlantUML"
        onClose={() => trigger.current?.focus({ preventScroll: true })}
      >
        <Button variant="outline" onClick={() => dialog.current?.close()}>
          Вернуться к схеме
        </Button>
        <DiagramSource puml={props.puml} open />
        <div className="diagram-actions">
          <DiagramDownloads {...props} />
        </div>
      </dialog>
    </>
  );
}
