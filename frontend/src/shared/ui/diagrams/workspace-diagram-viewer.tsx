import { useRef, type ReactNode, type RefObject } from 'react';
import { Maximize2 } from 'lucide-react';
import { Button } from '../button';
import { DiagramSurface } from './diagram-surface';
import { DiagramHelp, DiagramCode } from './diagram-help';
import { DiagramDownloads } from './diagram-source';

type Props = {
  title: string;
  src: string;
  puml: string;
  pumlHref: string;
  svgHref: string;
  help: ReactNode;
  canvasRef?: RefObject<HTMLDivElement | null>;
  focusPoint?: { x: number; y: number } | undefined;
};

export function WorkspaceDiagramViewer(props: Props) {
  const dialog = useRef<HTMLDialogElement>(null);
  const closeButton = useRef<HTMLButtonElement>(null);
  const dialogCanvas = useRef<HTMLDivElement>(null);
  const expand = useRef<HTMLButtonElement>(null);
  return (
    <>
      <WorkspaceSurface {...props}>
        <Button ref={expand} variant="outline" onClick={() => dialog.current?.showModal()}>
          <Maximize2 size={16} aria-hidden="true" /> Развернуть схему
        </Button>
      </WorkspaceSurface>
      <div className="diagram-actions">
        <DiagramDownloads {...props} />
      </div>
      <dialog
        ref={dialog}
        className="diagram-dialog"
        aria-label={`Увеличенная схема: ${props.title}`}
        onClose={() => expand.current?.focus({ preventScroll: true })}
        onKeyDown={(event) => {
          if (event.key !== 'Tab') return;
          if (event.shiftKey && event.target === closeButton.current) {
            event.preventDefault();
            dialogCanvas.current?.focus();
          }
          if (!event.shiftKey && event.target === dialogCanvas.current) {
            event.preventDefault();
            closeButton.current?.focus();
          }
        }}
      >
        <Button ref={closeButton} variant="outline" onClick={() => dialog.current?.close()}>
          Закрыть схему
        </Button>
        <h3>{props.title}</h3>
        <WorkspaceSurface {...props} canvasRef={dialogCanvas} />
      </dialog>
    </>
  );
}

function WorkspaceSurface({ children, ...props }: Props & { children?: ReactNode }) {
  return (
    <DiagramSurface
      canvasRef={props.canvasRef}
      src={props.src}
      title={props.title}
      focusPoint={props.focusPoint}
      fitWidth
      leadingTools={<DiagramHelp>{props.help}</DiagramHelp>}
      trailingTools={
        <>
          <DiagramCode {...props} />
          {children}
        </>
      }
    />
  );
}
