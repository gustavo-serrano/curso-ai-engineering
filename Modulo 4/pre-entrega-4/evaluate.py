"""Precision@5 y Recall@5 por chunks únicos; nunca genera respuestas LLM."""
import argparse
import json
import statistics
import time
from config import BASE_DIR
from corpus import atomic_json


def metrics(retrieved, relevant, k=5):
    if k < 1:
        raise ValueError('k debe ser positivo.')
    relevant = set(relevant)
    if not relevant:
        raise ValueError('El Golden Set debe declarar al menos un relevante por pregunta.')
    ids = list(dict.fromkeys(retrieved))[:k]
    hits = len(set(ids) & relevant)
    return {'precision_at_5': hits / k, 'recall_at_5': hits / len(relevant)}


def evaluate(system, golden, modes):
    if golden['unit'] != 'chunk_id' or golden['corpus_version'] != system.corpus['version']:
        raise ValueError('Golden Set y corpus no coinciden. No se ajustan etiquetas automáticamente.')
    known = {d.metadata['chunk_id']: d.metadata['source'] for d in system.documents}
    for q in golden['questions']:
        relevant = q['relevant_chunk_ids']
        if not relevant or len(relevant) != len(set(relevant)) or not set(relevant) <= known.keys():
            raise ValueError('IDs relevantes vacíos, duplicados o desconocidos.')
        if set(q['expected_documents']) != {known[id_] for id_ in relevant}:
            raise ValueError('Los documentos esperados no corresponden a los chunks etiquetados.')
    rows = []
    methods = {'semantic': system.semantic_search, 'bm25': system.bm25_search, 'hybrid': system.hybrid_search}
    for q in golden['questions']:
        for mode in modes:
            start = time.perf_counter()
            docs = methods[mode](q['question'])
            latency = (time.perf_counter() - start) * 1000
            ids = list(dict.fromkeys(d.metadata['chunk_id'] for d in docs))[:5]
            row = {'question_id': q['id'], 'mode': mode, 'retrieved_ids': ids,
                   **metrics(ids, q['relevant_chunk_ids']), 'latency_ms': latency}
            rows.append(row)
            print(json.dumps(row, ensure_ascii=False))
    averages = {mode: {key: statistics.mean(r[key] for r in rows if r['mode'] == mode)
                       for key in ('precision_at_5', 'recall_at_5', 'latency_ms')} for mode in modes}
    print(json.dumps({'averages': averages}, indent=2))
    return {'corpus_version': system.corpus['version'], 'unit': 'chunk_id',
            'rows': rows, 'averages': averages,
            'latency_scope': 'Consulta con modelo y recuperadores cargados; sin inicialización ni generación.'}


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--bm25-only', action='store_true', help='Evaluación léxica local real, sin simular Pinecone.')
    args = parser.parse_args()
    from rag import RAGSystem
    system = RAGSystem(lexical_only=args.bm25_only)
    golden = json.loads((BASE_DIR / 'golden_set.json').read_text(encoding='utf-8'))
    report = evaluate(system, golden, ['bm25'] if args.bm25_only else ['semantic', 'bm25', 'hybrid'])
    atomic_json(system.settings.artifact_dir / ('evaluation_bm25.json' if args.bm25_only else 'evaluation.json'), report)


if __name__ == '__main__':
    from cli import run
    run(main)
