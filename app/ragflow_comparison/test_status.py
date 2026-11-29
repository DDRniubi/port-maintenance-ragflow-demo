"""Status must distinguish published versions, draft versions and channel readiness."""
from unittest import TestCase
from .status import catalog_rows


def document(identifier='DOC', version='W2', **extra):
    return dict(id=identifier, title=identifier, edition=version, **extra)


def draft(identifier='DRAFT', document_id='DOC', revision=3, **extra):
    metadata=document(document_id, 'W'+str(revision), allowed_roles=['reader','reviewer'])
    return dict(id=identifier, document_id=document_id, revision=revision, state='DRAFT',
                payload=dict(metadata=metadata, issues=[], **extra), created='2026-11-26')


class CatalogStatus(TestCase):
    def test_draft_does_not_replace_current_published_version(self):
        rows=catalog_rows({'DOC':dict(synced=True)}, [document()], [draft()], 'reviewer')
        self.assertEqual(rows[0]['version'], 'W2')
        self.assertEqual(rows[0]['draft']['version'], 'W3')
        self.assertTrue(rows[0]['synced'])

    def test_previous_remote_version_is_not_current_sync(self):
        row=catalog_rows({'DOC':dict(synced=False)}, [document()], [], 'reviewer', ['DOC'])[0]
        self.assertEqual(row['sync_state'], 'outdated')
        self.assertFalse(row['synced'])

    def test_new_document_draft_is_not_searchable(self):
        row=catalog_rows({}, [], [draft()], 'reviewer')[0]
        self.assertFalse(row['published'])
        self.assertIsNone(row['version'])
        self.assertEqual(row['sync_state'], 'draft')

    def test_hidden_draft_does_not_leak_through_catalog(self):
        item=draft();item['payload']['metadata']['allowed_roles']=['reviewer']
        self.assertEqual(catalog_rows({}, [], [item], 'reader'), [])
        self.assertEqual(catalog_rows({}, [], [draft()], 'reader', ['DOC']), [])

    def test_empty_graph_is_not_reported_as_unprocessed(self):
        docs=[document(graph_snapshot_id='GRAPH', _graph_snapshot=dict(relations=[]))]
        self.assertEqual(catalog_rows({}, docs, [], 'reviewer')[0]['graph']['code'], 'empty')
        self.assertEqual(catalog_rows({}, [document()], [], 'reviewer')[0]['graph']['code'], 'none')

    def test_latest_draft_and_processing_status(self):
        older=draft(revision=3);latest=draft('LATEST',revision=4)
        row=catalog_rows({}, [document()], [older,latest], 'reviewer', syncing_ids=['DOC'])[0]
        self.assertEqual(row['draft']['id'], 'LATEST')
        self.assertEqual(row['sync_state'], 'syncing')
    def test_abandoned_older_draft_is_not_pending_after_publication(self):
        old=draft(revision=1)
        row=catalog_rows({}, [document(revision=2)], [old], 'reviewer')[0]
        self.assertIsNone(row['draft'])
    def test_failure_does_not_override_a_current_successful_sync(self):
        self.assertEqual(catalog_rows({}, [document()], [], 'reviewer', failed_ids=['DOC'])[0]['sync_state'], 'failed')
        row=catalog_rows({'DOC':dict(synced=True)}, [document()], [], 'reviewer', failed_ids=['DOC'])[0]
        self.assertEqual(row['sync_state'], 'ready')
    def test_removal_and_partial_failure_override_historical_sync(self):
        for state,code in [('REMOVED','removed'),('FAILED','removal_failed'),('REMOVING','removing')]:
            row=catalog_rows({'DOC':dict(synced=False,removal_state=state,can_remove=True)},[document()],[],'reviewer',['DOC'])[0]
            self.assertFalse(row['synced']);self.assertEqual(row['sync_state'],code)
