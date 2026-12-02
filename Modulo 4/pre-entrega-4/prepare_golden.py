"""Materializa juicios previos en IDs reales; nunca ejecuta recuperación."""
import json
from config import BASE_DIR, load_settings
from corpus import atomic_json, corpus_documents, load_corpus


def main():
    corpus = load_corpus(load_settings())
    docs = corpus_documents(corpus)
    definition = json.loads((BASE_DIR / 'golden_definition.json').read_text(encoding='utf-8'))
    target = BASE_DIR / 'golden_set.json'
    if target.exists():
        raise ValueError('golden_set.json ya existe. Los juicios no se sobrescriben automáticamente.')
    questions = []
    for item in definition['questions']:
        relevant = [d for d in docs if d.metadata['source'] in item['sources']
                    and any(anchor in d.page_content for anchor in item['anchors'])]
        if not relevant:
            raise ValueError(f'No hay chunks para {item["id"]}; revisá las anclas sin consultar rankings.')
        questions.append({**item, 'relevant_chunk_ids': [d.metadata['chunk_id'] for d in relevant],
            'expected_documents': sorted({d.metadata['source'] for d in relevant})})
    atomic_json(target, {'unit': 'chunk_id', 'corpus_version': corpus['version'],
                         'label_policy': definition['label_policy'], 'questions': questions})
    print('Golden Set materializado sin ejecutar recuperación. Revisá las evidencias antes de evaluar.')


if __name__ == '__main__':
    from cli import run
    run(main)
