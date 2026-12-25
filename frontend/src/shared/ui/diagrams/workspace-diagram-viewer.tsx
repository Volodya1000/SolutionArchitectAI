import { useRef, type ReactNode, type RefObject } from 'react';
import { Maximize2, X } from 'lucide-react';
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
        <header className="diagram-dialog-heading">
          <h3>{props.title}</h3>
          <Button ref={closeButton} variant="outline" onClick={() => dialog.current?.close()}>
            <X size={18} aria-hidden="true" />
            Закрыть схему
          </Button>
        </header>
        <WorkspaceSurface {...props} canvasRef={dialogCanvas} />
      </dialog>
    </>
  );
}

function WorkspaceSurface({ children, ...props }: Props & { children?: ReactNode }) {
  const localCanvas = useRef<HTMLDivElement>(null);
  const canvas = props.canvasRef ?? localCanvas;
  const scroll = useRef({ left: 0, top: 0 });
  const rememberScroll = () => {
    const element = canvas.current;
    if (!element) return;
    scroll.current = { left: element.scrollLeft, top: element.scrollTop };
    element.scrollTo({ ...scroll.current, behavior: 'instant' });
  };
  const restoreScroll = () => canvas.current?.scrollTo({ ...scroll.current, behavior: 'instant' });
  return (
    <DiagramSurface
      canvasRef={canvas}
      src={props.src}
      title={props.title}
      focusPoint={props.focusPoint}
      fitWidth
      readable
      leadingTools={
        <DiagramHelp onOpen={rememberScroll} onReturn={restoreScroll}>
          {props.help}
        </DiagramHelp>
      }
      trailingTools={
        <>
          <DiagramCode {...props} />
          {children}
        </>
      }
    />
  );
}
