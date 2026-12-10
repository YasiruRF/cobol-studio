// Studio shell (W-01). Samples are read on the server; everything interactive lives under StudioProvider.
import { ActionBar } from "@/components/ActionBar";
import { EdgecasePanel } from "@/components/EdgecasePanel";
import { EditorPanel } from "@/components/EditorPanel";
import { KeyboardShortcuts } from "@/components/KeyboardShortcuts";
import { Onboarding } from "@/components/Onboarding";
import { SimulatorPanel } from "@/components/SimulatorPanel";
import { StatusBar } from "@/components/StatusBar";
import { StudioProvider } from "@/components/StudioProvider";
import { Toaster } from "@/components/Toaster";
import { VisualiserPanel } from "@/components/VisualiserPanel";
import { Workspace } from "@/components/Workspace";
import { loadSamples } from "@/lib/samples";

export default function Home() {
  return (
    <StudioProvider samples={loadSamples()}>
      <div className="flex h-screen flex-col">
        <ActionBar />
        <Workspace
          panels={{
            editor: <EditorPanel />,
            simulator: <SimulatorPanel />,
            visualiser: <VisualiserPanel />,
            edgecase: <EdgecasePanel />,
          }}
        />
        <StatusBar />
      </div>
      <Toaster />
      <KeyboardShortcuts />
      <Onboarding />
    </StudioProvider>
  );
}
