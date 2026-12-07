package org.wku.traceability.papyrus.exporter;

import java.io.PrintWriter;
import java.io.StringWriter;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.nio.file.StandardCopyOption;
import java.util.HashMap;
import java.util.Map;
import java.util.concurrent.CountDownLatch;
import java.util.concurrent.TimeUnit;

import org.eclipse.core.resources.IProject;
import org.eclipse.core.resources.IProjectDescription;
import org.eclipse.core.resources.ResourcesPlugin;
import org.eclipse.core.runtime.NullProgressMonitor;
import org.eclipse.core.runtime.IStatus;
import org.eclipse.core.runtime.jobs.Job;
import org.eclipse.core.runtime.jobs.JobChangeAdapter;
import org.eclipse.core.runtime.jobs.IJobChangeEvent;
import org.eclipse.emf.common.util.URI;
import org.eclipse.equinox.app.IApplication;
import org.eclipse.equinox.app.IApplicationContext;
import org.eclipse.ui.internal.ide.application.IDEApplication;
import org.eclipse.papyrus.infra.gmfdiag.export.actions.ExportAllDiagramsParameter;
import org.eclipse.papyrus.infra.gmfdiag.export.engine.ExportAllDiagramsEngine;

/** Exports the two classic GMF diagrams from a generated Papyrus model. */
public final class ExportApplication implements IApplication {
    private final IDEApplication workbench = new IDEApplication();

    @Override
    public Object start(IApplicationContext context) {
        Map<String, String> options = new HashMap<>();
        try {
            String[] arguments = (String[]) context.getArguments().get(IApplicationContext.APPLICATION_ARGS);
            if (arguments == null || arguments.length % 2 != 0) {
                throw new IllegalArgumentException("Expected --project, --output, and --status arguments");
            }
            for (int index = 0; index < arguments.length; index += 2) {
                options.put(arguments[index], arguments[index + 1]);
            }
            System.setProperty("WKU_PAPYRUS_EXPORT_PROJECT", required(options, "--project"));
            System.setProperty("WKU_PAPYRUS_EXPORT_OUTPUT", required(options, "--output"));
            System.setProperty("WKU_PAPYRUS_EXPORT_STATUS", required(options, "--status"));
            return workbench.start(context);
        } catch (Throwable error) {
            error.printStackTrace(System.err);
            return Integer.valueOf(2);
        }
    }

    static int run(String projectArg, String outputArg, String statusArg) {
        Path status = Path.of(statusArg).toAbsolutePath().normalize();
        try {
            Path project = Path.of(projectArg).toAbsolutePath().normalize();
            Path output = Path.of(outputArg).toAbsolutePath().normalize();
            for (String extension : new String[] {"uml", "notation", "di"}) {
                if (!Files.isRegularFile(project.resolve("Traceability." + extension))) {
                    throw new IllegalArgumentException("Missing Papyrus model file: Traceability." + extension);
                }
            }
            Files.createDirectories(output);
            exportWithPapyrusEngine(project, output);
            writeStatus(status, "ok", null, output);
            return 0;
        } catch (Throwable error) {
            error.printStackTrace(System.err);
            try {
                writeStatus(status, "error", error, null);
            } catch (Exception statusError) {
                statusError.printStackTrace(System.err);
            }
            return 2;
        }
    }

    private static void exportWithPapyrusEngine(Path project, Path output) throws Exception {
        IProject outputProject = ResourcesPlugin.getWorkspace().getRoot().getProject("PapyrusExportOutput");
        if (!outputProject.exists()) {
            IProjectDescription description = ResourcesPlugin.getWorkspace()
                    .newProjectDescription(outputProject.getName());
            description.setLocationURI(output.toUri());
            outputProject.create(description, new NullProgressMonitor());
        }
        if (!outputProject.isOpen()) {
            outputProject.open(new NullProgressMonitor());
        }
        ExportAllDiagramsParameter parameter = new ExportAllDiagramsParameter(
                URI.createFileURI(project.resolve("Traceability.di").toString()));
        parameter.setOutputDirectory(outputProject);
        parameter.setExportFormat("png");
        parameter.setDisplayStatus(false);
        ExportAllDiagramsEngine engine = new ExportAllDiagramsEngine();
        engine.initialise(parameter);
        CountDownLatch completed = new CountDownLatch(1);
        IStatus[] jobStatus = new IStatus[1];
        JobChangeAdapter listener = new JobChangeAdapter() {
            @Override
            public void done(IJobChangeEvent event) {
                if (event.getJob().getClass().getName().startsWith(
                        "org.eclipse.papyrus.infra.gmfdiag.export.engine.ExportAllDiagramsEngine$")) {
                    jobStatus[0] = event.getResult();
                    completed.countDown();
                }
            }
        };
        Job.getJobManager().addJobChangeListener(listener);
        try {
            engine.exportDiagramsToImages();
            if (!completed.await(150, TimeUnit.SECONDS)) {
                throw new IllegalStateException("Papyrus Export All Diagrams timed out");
            }
        } finally {
            Job.getJobManager().removeJobChangeListener(listener);
        }
        if (jobStatus[0] == null || !jobStatus[0].isOK()) {
            throw new IllegalStateException("Papyrus Export All Diagrams job failed: " + jobStatus[0]);
        }
        Path classImage = null;
        Path useCaseImage = null;
        try (var files = Files.list(output)) {
            for (Path image : files.filter(path -> path.getFileName().toString().toLowerCase().endsWith(".png")).toList()) {
                String name = image.getFileName().toString().toLowerCase();
                if (name.contains("class")) {
                    classImage = image;
                } else if (name.contains("use") && name.contains("case")) {
                    useCaseImage = image;
                }
            }
        }
        if (classImage == null || useCaseImage == null) {
            throw new IllegalStateException("Papyrus produced no class or use case PNG in " + output);
        }
        Files.move(classImage, output.resolve("class_diagram_papyrus.png"),
                StandardCopyOption.REPLACE_EXISTING);
        Files.move(useCaseImage, output.resolve("use_case_diagram_papyrus.png"),
                StandardCopyOption.REPLACE_EXISTING);
    }

    private static String required(Map<String, String> options, String key) {
        String value = options.get(key);
        if (value == null || value.isBlank()) {
            throw new IllegalArgumentException("Missing " + key);
        }
        return value;
    }

    private static void writeStatus(Path path, String state, Throwable error, Path output)
            throws Exception {
        Files.createDirectories(path.getParent());
        StringBuilder json = new StringBuilder("{\"status\":\"").append(state).append('"');
        if (output != null) {
            json.append(",\"output\":\"").append(escape(output.toString())).append('"');
        }
        if (error != null) {
            StringWriter buffer = new StringWriter();
            error.printStackTrace(new PrintWriter(buffer));
            json.append(",\"error\":\"").append(escape(buffer.toString())).append('"');
        }
        json.append("}\n");
        Files.writeString(path, json.toString(), StandardCharsets.UTF_8);
    }

    private static String escape(String value) {
        return value.replace("\\", "\\\\").replace("\"", "\\\"")
                .replace("\r", "\\r").replace("\n", "\\n").replace("\t", "\\t");
    }

    @Override
    public void stop() {
        workbench.stop();
    }
}
