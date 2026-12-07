# Collaborative AI Agent for Software Development

**Wenzhou-Kean University · CIS Capstone · Group 2 · Modeling and Design**

How can a development team trace a requirement through design, implementation, and testing? This capstone explores that question through the design of a traceability application. The application represents requirements, models, code, and tests as artifacts. Trace links record how those artifacts relate, and evidence records why a link was made.

Group 2 focused on modeling and design. The final design report describes the application’s use cases, data model, interface behavior, and validation rules. This repository also includes the Python agent source and the delivered application code so readers can compare the design decisions with their implementation.

## Project deliverables

| Resource | What you’ll find |
| --- | --- |
| [Project poster (PDF)](deliverable/Group2_Capstone_Poster_Modeling_and_Design.pdf) | A one-page introduction to the project. Start here for a quick overview. |
| [Narrated presentation (MP4)](deliverable/Capstone_Modeling_and_Design_Demo.mp4) | A narrated walkthrough of the modeling and design work. |
| [Presentation slides (PowerPoint)](deliverable/Collaborative_AI_Agent_for_Software_Development_Outline_Revised.pptx) | The slide deck accompanying the presentation. |
| [Capstone thesis (Word)](deliverable/Group2_Design_Agent_Thesis_Revised_20261122_v19.docx) | The full academic report on Group 2’s work. |
| [Final Design Work, DW-04 revision r002 (Word)](outputs/01a1bf76-6149-7f73-8329-1de1897e31a2/DW04_Final_Design_Package_20261112_r002/DW04_Design_Work_Revision_20261112_r002.docx) | The detailed specification, including use cases, data definitions, and expected behavior when validation fails. |

## Explore the code

- [Agent project and setup guide](traceability-crewai/README.md) — Python environment setup and an introduction to the CrewAI project.
- [Design Agent](traceability-crewai/src/traceability_crew/design/) — Source for the agent that prepares design specifications for the coding stage.
- [Delivered application](deliverable/traceability_app/) — Python domain classes, application services, a SQL Server storage adapter, and the schema contract.
- [Tests](traceability-crewai/tests/) — Test code for the agent workflow and application components.

To follow one design decision into the code, start with **Validate Trace Links** in the DW-04 document. Then open the [application service](deliverable/traceability_app/application_service.py) and the [traceability rule](deliverable/traceability_app/domain/traceability_rule.py) to see how the implementation represents and checks a link.
