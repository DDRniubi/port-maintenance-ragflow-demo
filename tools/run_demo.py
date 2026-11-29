"""Initialize a fresh local session from public fixtures, then serve the demo."""
import shutil
from runtime import ROOT,APP,environment

def prepare():
    environment()
    source=APP/'graphrag_manual_demo/source/EM_1110-2-3200.pdf'
    if not source.exists():raise SystemExit('Run: python tools/fetch_assets.py --documents (and --models for local retrieval)')
    for folder in ['embedding_calls','visual_calls']:
        target=APP/'outputs/dynamic_kb_presentation_20261104/model_cache'/folder
        target.mkdir(parents=True,exist_ok=True)
        for src in (ROOT/'fixtures/precomputed'/folder).glob('*.json'):
            if not (target/src.name).exists():shutil.copyfile(src,target/src.name)

if __name__=='__main__':
    prepare()
    from ragflow_comparison.server import main
    main()
