import { A2uiSurface } from "@a2ui/react";
import type { SurfaceModel } from "@a2ui/web_core/v1_0";
import type { ReactCatalogComponent } from "@a2ui/react";

interface A2UISurfaceProps {
  surface: SurfaceModel<ReactCatalogComponent>;
}

export function A2UISurface({ surface }: A2UISurfaceProps) {
  return <A2uiSurface surface={surface} />;
}
