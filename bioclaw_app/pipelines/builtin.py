def default_pipelines() -> dict[str, str]:
    return {
        "qc": "fastqc {input} -o {output_dir}",
        "align": "bwa mem {reference} {input_r1} {input_r2} > {output_sam}",
        "variant": "bcftools mpileup -f {reference} {input_bam} | bcftools call -mv -Oz -o {output_vcf}",
    }
