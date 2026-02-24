import argparse
import shutil
import subprocess
import sys
from pathlib import Path

from bioclaw_app.cli.pipeline import cmd_run
from bioclaw_app.core.constants import CONFIG_DIR
from bioclaw_app.core.install_guide import build_install_guide
from bioclaw_app.core.report import build_pipeline_report, write_pipeline_report
from bioclaw_app.core.time_utils import now_iso
from bioclaw_app.core.workspace import ensure_dir, load_config, workspace_from_value, write_config
from bioclaw_app.pipelines.builtin import default_pipelines


def _prompt_if_missing(current: str | None, label: str, default: str | None = None) -> str:
    if current:
        return current
    if not sys.stdin.isatty():
        raise RuntimeError(f"Missing required value: {label}")
    prompt = f"{label}"
    if default:
        prompt += f" [{default}]"
    prompt += ": "
    value = input(prompt).strip()
    if not value and default is not None:
        value = default
    if not value:
        raise RuntimeError(f"Missing required value: {label}")
    return value


def _prompt_yes_no(question: str, default_yes: bool = True) -> bool:
    if not sys.stdin.isatty():
        return default_yes
    suffix = "[Y/n]" if default_yes else "[y/N]"
    raw = input(f"{question} {suffix}: ").strip().lower()
    if raw == "":
        return default_yes
    return raw in ("y", "yes")


def _open_path_with_default_app(path: Path) -> tuple[bool, str]:
    target = str(path)
    if sys.platform.startswith("darwin"):
        cmd = ["open", target]
    elif sys.platform.startswith("linux"):
        opener = shutil.which("xdg-open")
        if not opener:
            return False, "xdg-open not found"
        cmd = [opener, target]
    else:
        return False, f"Unsupported platform: {sys.platform}"

    try:
        proc = subprocess.run(cmd, capture_output=True, text=True)
    except Exception as exc:
        return False, str(exc)
    if proc.returncode != 0:
        detail = (proc.stderr or proc.stdout or "").strip()
        return False, detail or f"exit={proc.returncode}"
    return True, "ok"


def cmd_wizard_qc(args: argparse.Namespace) -> int:
    workspace = args.workspace
    input_path = _prompt_if_missing(args.input, "FASTQ input path (inside workspace)")
    output_dir = _prompt_if_missing(args.output_dir, "QC output directory", default="results/qc")
    project = args.project
    if sys.stdin.isatty() and not project:
        maybe_project = input("Project name (optional): ").strip()
        project = maybe_project or None
    run_now = args.run_now
    if sys.stdin.isatty() and not args.no_prompt:
        run_now = _prompt_yes_no("Run QC now?", default_yes=True)
    if not run_now:
        print("Wizard prepared parameters:")
        print(f"  input={input_path}")
        print(f"  output_dir={output_dir}")
        if project:
            print(f"  project={project}")
        print("To execute later:")
        cmd = f"python3 bioclaw.py run qc --param input={input_path} --param output_dir={output_dir}"
        if project:
            cmd += f" --project {project}"
        if workspace:
            cmd += f" --workspace {workspace}"
        print(f"  {cmd}")
        return 0

    run_args = argparse.Namespace(
        workspace=workspace,
        project=project,
        timeout_sec=args.timeout_sec,
        cpu_seconds=args.cpu_seconds,
        memory_mb=args.memory_mb,
        pipeline="qc",
        param=[f"input={input_path}", f"output_dir={output_dir}"],
    )
    return cmd_run(run_args)


def cmd_wizard_align(args: argparse.Namespace) -> int:
    workspace = args.workspace
    reference = _prompt_if_missing(args.reference, "Reference path (inside workspace)")
    input_r1 = _prompt_if_missing(args.input_r1, "FASTQ R1 path (inside workspace)")
    input_r2 = _prompt_if_missing(args.input_r2, "FASTQ R2 path (inside workspace)")
    output_sam = _prompt_if_missing(args.output_sam, "Output SAM path", default="results/align/output.sam")
    project = args.project
    if sys.stdin.isatty() and not project:
        maybe_project = input("Project name (optional): ").strip()
        project = maybe_project or None
    run_now = args.run_now
    if sys.stdin.isatty() and not args.no_prompt:
        run_now = _prompt_yes_no("Run alignment now?", default_yes=True)
    if not run_now:
        print("Wizard prepared parameters:")
        print(f"  reference={reference}")
        print(f"  input_r1={input_r1}")
        print(f"  input_r2={input_r2}")
        print(f"  output_sam={output_sam}")
        if project:
            print(f"  project={project}")
        print("To execute later:")
        cmd = (
            "python3 bioclaw.py run align "
            f"--param reference={reference} --param input_r1={input_r1} "
            f"--param input_r2={input_r2} --param output_sam={output_sam}"
        )
        if project:
            cmd += f" --project {project}"
        if workspace:
            cmd += f" --workspace {workspace}"
        print(f"  {cmd}")
        return 0

    run_args = argparse.Namespace(
        workspace=workspace,
        project=project,
        timeout_sec=args.timeout_sec,
        cpu_seconds=args.cpu_seconds,
        memory_mb=args.memory_mb,
        pipeline="align",
        param=[
            f"reference={reference}",
            f"input_r1={input_r1}",
            f"input_r2={input_r2}",
            f"output_sam={output_sam}",
        ],
    )
    return cmd_run(run_args)


def _ensure_pipeline_template(workspace: str | None, pipeline_name: str) -> None:
    root = workspace_from_value(workspace)
    cfg = load_config(root)
    pipelines = cfg.setdefault("pipelines", {})
    defaults = default_pipelines()
    if pipeline_name in pipelines:
        return
    if pipeline_name not in defaults:
        raise RuntimeError(f"No default template for pipeline: {pipeline_name}")
    pipelines[pipeline_name] = defaults[pipeline_name]
    write_config(root, cfg)
    print(f"Added missing pipeline template `{pipeline_name}` into {root / CONFIG_DIR / 'config.json'}")


def cmd_wizard_variant(args: argparse.Namespace) -> int:
    workspace = args.workspace
    reference = _prompt_if_missing(args.reference, "Reference path (inside workspace)")
    input_bam = _prompt_if_missing(args.input_bam, "Input BAM path (inside workspace)")
    output_vcf = _prompt_if_missing(args.output_vcf, "Output VCF path", default="results/variant/output.vcf.gz")
    project = args.project
    if sys.stdin.isatty() and not project:
        maybe_project = input("Project name (optional): ").strip()
        project = maybe_project or None
    run_now = args.run_now
    if sys.stdin.isatty() and not args.no_prompt:
        run_now = _prompt_yes_no("Run variant calling now?", default_yes=True)
    if not run_now:
        print("Wizard prepared parameters:")
        print(f"  reference={reference}")
        print(f"  input_bam={input_bam}")
        print(f"  output_vcf={output_vcf}")
        if project:
            print(f"  project={project}")
        print("To execute later:")
        cmd = (
            "python3 bioclaw.py run variant "
            f"--param reference={reference} --param input_bam={input_bam} "
            f"--param output_vcf={output_vcf}"
        )
        if project:
            cmd += f" --project {project}"
        if workspace:
            cmd += f" --workspace {workspace}"
        print(f"  {cmd}")
        return 0

    _ensure_pipeline_template(workspace, "variant")
    run_args = argparse.Namespace(
        workspace=workspace,
        project=project,
        timeout_sec=args.timeout_sec,
        cpu_seconds=args.cpu_seconds,
        memory_mb=args.memory_mb,
        pipeline="variant",
        param=[
            f"reference={reference}",
            f"input_bam={input_bam}",
            f"output_vcf={output_vcf}",
        ],
    )
    return cmd_run(run_args)


def cmd_wizard_report(args: argparse.Namespace) -> int:
    root = workspace_from_value(args.workspace)
    content = build_pipeline_report(root, project=args.project, limit=args.limit)
    output = args.output
    if not output:
        stamp = now_iso().replace(":", "").replace("+", "_").replace("-", "")
        output = f"reports/pipeline-report-{stamp}.md"
    output_path = root / output if not Path(output).is_absolute() else Path(output)
    write_pipeline_report(content, output_path)
    print(f"Report written: {output_path}")
    if args.open:
        ok, detail = _open_path_with_default_app(output_path)
        if ok:
            print("Opened report with default app.")
        else:
            print(f"Warning: report generated, but open failed: {detail}")
            print("Next step: open the file manually in your Markdown viewer.")
    if args.print:
        print("")
        print(content)
    return 0


def cmd_wizard_install_tools(args: argparse.Namespace) -> int:
    root = workspace_from_value(args.workspace)
    cfg = load_config(root)
    guide = build_install_guide(cfg)
    print(f"Workspace: {root}")
    print(f"Linux distro: {guide['linux_distro']}")
    print(f"Detected package manager: {guide['pkg_manager']}")
    missing = guide["missing_tools"]
    if not missing:
        print("All required tools are already available in PATH.")
        return 0
    print("Missing tools:")
    for tool in missing:
        print(f"- {tool}")
    print("")
    print("Suggested install command (not executed):")
    print(guide["suggested_command"])
    if args.show_doctor:
        print("")
        print("Tip: run `python3 bioclaw.py doctor --workspace " f"{root}` after installing tools.")
    return 0


def cmd_wizard_setup_project(args: argparse.Namespace) -> int:
    root = workspace_from_value(args.workspace)
    project = args.project
    if not project and sys.stdin.isatty() and not args.no_prompt:
        project = input("Project name (optional, default: workspace root): ").strip() or None
    base_dir = root / "projects" / project if project else root
    dirs = [
        base_dir / "data" / "raw",
        base_dir / "data" / "processed",
        base_dir / "refs",
        base_dir / "results" / "qc",
        base_dir / "results" / "align",
        base_dir / "results" / "variant",
        base_dir / "reports",
        base_dir / "logs",
    ]
    for d in dirs:
        ensure_dir(d)

    readme = base_dir / "PROJECT_README.md"
    if not readme.exists() or args.overwrite:
        title = f"Project: {project}" if project else "Project Workspace"
        readme.write_text(
            "\n".join(
                [
                    f"# {title}",
                    "",
                    "## Suggested Layout",
                    "- `data/raw/`: original sequencing files",
                    "- `data/processed/`: cleaned/intermediate files",
                    "- `refs/`: reference genome and indices",
                    "- `results/qc/`: QC outputs",
                    "- `results/align/`: alignment outputs",
                    "- `results/variant/`: variant calling outputs",
                    "- `reports/`: summary markdown reports",
                    "- `logs/`: extra project logs",
                    "",
                    "## Suggested First Steps",
                    "1. Run `python3 bioclaw.py doctor --workspace <workspace>`",
                    "2. Run `python3 bioclaw.py wizard install-tools --workspace <workspace>` if tools are missing",
                    "3. Start with `wizard qc`, then `wizard align`, then `wizard variant`",
                    "",
                ]
            ),
            encoding="utf-8",
        )

    print(f"Project scaffold created: {base_dir}")
    for d in dirs:
        print(f"- {d}")
    print(f"- {readme}")
    return 0


def register_wizard_parser(subparsers: argparse._SubParsersAction) -> None:
    wizp = subparsers.add_parser("wizard", help="Interactive guided workflows")
    wizsub = wizp.add_subparsers(dest="wizard_cmd", required=True)

    wizqc = wizsub.add_parser("qc", help="Guided QC workflow (fastqc)")
    wizqc.add_argument("--workspace", help="Workspace root path (optional if cwd is inside)")
    wizqc.add_argument("--project", help="Project name")
    wizqc.add_argument("--input", help="FASTQ input path (inside workspace)")
    wizqc.add_argument("--output-dir", help="QC output directory (inside workspace)")
    wizqc.add_argument("--timeout-sec", type=int, help="Timeout override")
    wizqc.add_argument("--cpu-seconds", type=int, help="CPU limit override")
    wizqc.add_argument("--memory-mb", type=int, help="Memory limit override")
    wizqc.add_argument("--run-now", action="store_true", help="Run immediately without asking")
    wizqc.add_argument("--no-prompt", action="store_true", help="Disable interactive prompts")
    wizqc.set_defaults(func=cmd_wizard_qc)

    wizalign = wizsub.add_parser("align", help="Guided alignment workflow (bwa mem)")
    wizalign.add_argument("--workspace", help="Workspace root path (optional if cwd is inside)")
    wizalign.add_argument("--project", help="Project name")
    wizalign.add_argument("--reference", help="Reference path (inside workspace)")
    wizalign.add_argument("--input-r1", help="FASTQ R1 path (inside workspace)")
    wizalign.add_argument("--input-r2", help="FASTQ R2 path (inside workspace)")
    wizalign.add_argument("--output-sam", help="Output SAM path (inside workspace)")
    wizalign.add_argument("--timeout-sec", type=int, help="Timeout override")
    wizalign.add_argument("--cpu-seconds", type=int, help="CPU limit override")
    wizalign.add_argument("--memory-mb", type=int, help="Memory limit override")
    wizalign.add_argument("--run-now", action="store_true", help="Run immediately without asking")
    wizalign.add_argument("--no-prompt", action="store_true", help="Disable interactive prompts")
    wizalign.set_defaults(func=cmd_wizard_align)

    wizvar = wizsub.add_parser("variant", help="Guided variant-calling workflow (bcftools)")
    wizvar.add_argument("--workspace", help="Workspace root path (optional if cwd is inside)")
    wizvar.add_argument("--project", help="Project name")
    wizvar.add_argument("--reference", help="Reference path (inside workspace)")
    wizvar.add_argument("--input-bam", help="Input BAM path (inside workspace)")
    wizvar.add_argument("--output-vcf", help="Output VCF path (inside workspace)")
    wizvar.add_argument("--timeout-sec", type=int, help="Timeout override")
    wizvar.add_argument("--cpu-seconds", type=int, help="CPU limit override")
    wizvar.add_argument("--memory-mb", type=int, help="Memory limit override")
    wizvar.add_argument("--run-now", action="store_true", help="Run immediately without asking")
    wizvar.add_argument("--no-prompt", action="store_true", help="Disable interactive prompts")
    wizvar.set_defaults(func=cmd_wizard_variant)

    wizreport = wizsub.add_parser("report", help="Generate a Markdown summary report from recent runs")
    wizreport.add_argument("--workspace", help="Workspace root path (optional if cwd is inside)")
    wizreport.add_argument("--project", help="Filter runs by project")
    wizreport.add_argument("--limit", type=int, default=20, help="Maximum recent runs included")
    wizreport.add_argument("--output", help="Output markdown path (default: reports/pipeline-report-*.md)")
    wizreport.add_argument("--open", action="store_true", help="Open report with system default app")
    wizreport.add_argument("--print", action="store_true", help="Print report content to stdout")
    wizreport.set_defaults(func=cmd_wizard_report)

    wizinst = wizsub.add_parser("install-tools", help="Show suggested commands to install missing tools")
    wizinst.add_argument("--workspace", help="Workspace root path (optional if cwd is inside)")
    wizinst.add_argument("--show-doctor", action="store_true", help="Print a doctor follow-up hint")
    wizinst.set_defaults(func=cmd_wizard_install_tools)

    wizsetup = wizsub.add_parser("setup-project", help="Create a beginner-friendly project folder scaffold")
    wizsetup.add_argument("--workspace", help="Workspace root path (optional if cwd is inside)")
    wizsetup.add_argument("--project", help="Project name (creates under workspace/projects/<name>)")
    wizsetup.add_argument("--overwrite", action="store_true", help="Overwrite PROJECT_README.md if it exists")
    wizsetup.add_argument("--no-prompt", action="store_true", help="Disable interactive project prompt")
    wizsetup.set_defaults(func=cmd_wizard_setup_project)
