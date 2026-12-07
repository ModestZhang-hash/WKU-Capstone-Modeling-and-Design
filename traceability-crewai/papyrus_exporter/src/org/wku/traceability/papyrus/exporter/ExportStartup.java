package org.wku.traceability.papyrus.exporter;

import org.eclipse.swt.widgets.Display;
import org.eclipse.ui.IStartup;
import org.eclipse.ui.PlatformUI;

/** Runs the exporter after Papyrus has initialized its workbench services. */
public final class ExportStartup implements IStartup {
    @Override
    public void earlyStartup() {
        String project = System.getProperty("WKU_PAPYRUS_EXPORT_PROJECT", System.getenv("WKU_PAPYRUS_EXPORT_PROJECT"));
        if (project == null || project.isBlank()) {
            return;
        }
        String output = System.getProperty("WKU_PAPYRUS_EXPORT_OUTPUT", System.getenv("WKU_PAPYRUS_EXPORT_OUTPUT"));
        String status = System.getProperty("WKU_PAPYRUS_EXPORT_STATUS", System.getenv("WKU_PAPYRUS_EXPORT_STATUS"));
        if (output == null || status == null) {
            throw new IllegalArgumentException("Missing Papyrus export environment variables");
        }
        Display.getDefault().asyncExec(() -> {
            Thread worker = new Thread(() -> {
                try {
                    ExportApplication.run(project, output, status);
                } finally {
                    Display.getDefault().asyncExec(() -> PlatformUI.getWorkbench().close());
                }
            }, "papyrus-automated-export");
            worker.start();
        });
    }
}
