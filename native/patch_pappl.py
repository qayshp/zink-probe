"""Audited, exact-source fixes for our pinned PAPPL snapshot only.

The upstream driver structure has copies_supported, but its IPP advertising and
validation still hardcode 999 for non-streaming formats. Honor the driver bound.
No reference checkout is changed: this runs only on CI's build source copy.
"""

from pathlib import Path


def patch(root, *, synchronous_raster_errors=False):
    path = Path(root) / "pappl/printer-ipp.c"
    source = path.read_text()
    replacements = {
        'ippAddRange(client->response, IPP_TAG_PRINTER, "copies-supported", 1, 999);': 'ippAddRange(client->response, IPP_TAG_PRINTER, "copies-supported", 1, data->copies_supported);',
        "if (intvalue < 1 || intvalue > 999)": "if (intvalue < 1 || intvalue > driver_data.copies_supported)",
        "ippGetInteger(attr, 0) < 1 || ippGetInteger(attr, 0) > 999)": "ippGetInteger(attr, 0) < 1 || ippGetInteger(attr, 0) > client->printer->driver_data.copies_supported)",
    }
    for before, after in replacements.items():
        if source.count(before) != 1:
            raise ValueError(f"Pinned PAPPL patch precondition changed: {before}")
        source = source.replace(before, after)
    path.write_text(source)

    if not synchronous_raster_errors:
        return
    # Socket activation can leave the accept loop idle while a client is still
    # uploading a document or fetching its job status. An accepted socket can
    # no longer be handed to a newly activated process.
    path = Path(root) / "pappl/system.c"
    source = path.read_text()
    for old, new in [
        (
            "      // Resume listening\n",
            "      // Resume listening\n      cupsMutexLock(&system->clients_mutex);\n",
        ),
        (
            "      // Possible idle shutdown...\n",
            """      // Only this thread accepts connections. Check clients before jobs so
      // a client's final submission cannot race the job count and get stranded.
      cupsMutexLock(&system->clients_mutex);
      bool has_clients = system->num_clients > 0;
      cupsMutexUnlock(&system->clients_mutex);
""",
        ),
        ("      if (jcount == 0)\n", "      if (!has_clients && jcount == 0)\n"),
    ]:
        if source.count(old) != 1:
            raise ValueError(f"Pinned PAPPL idle shutdown precondition changed: {old}")
        source = source.replace(old, new)
    path.write_text(source)
    path = Path(root) / "pappl/job-ipp.c"
    source = path.read_text()
    before = """    _papplJobProcessRaster(job, client);

    goto complete_job;"""
    after = """    _papplJobProcessRaster(job, client);

    // Raster processing above is synchronous. Return permanent input rejection
    // in the submission response as well as the job record, so CUPS does not
    // mistake a successful HTTP/IPP exchange for a successful job.
    if (papplJobGetState(job) == IPP_JSTATE_ABORTED &&
        (papplJobGetReasons(job) & PAPPL_JREASON_DOCUMENT_UNPRINTABLE_ERROR))
      response_status = IPP_STATUS_ERROR_ATTRIBUTES_OR_VALUES;

    goto complete_job;"""
    pairs = [
        (
            "  // If we have a PWG or Apple raster file",
            "  ipp_status_t response_status = IPP_STATUS_OK;\n\n\n  // If we have a PWG or Apple raster file",
        ),
        (before, after),
        (
            "  // Return the job info...\n  papplClientRespondIPP(client, IPP_STATUS_OK, NULL);",
            "  // Return the job info...\n"
            "  if (response_status == IPP_STATUS_OK)\n"
            "    papplClientRespondIPP(client, IPP_STATUS_OK, NULL);\n"
            "  else\n"
            '    papplClientRespondIPP(client, response_status, "%s", "Unsupported raster: use one supported page and one copy.");',
        ),
    ]
    for old, new in pairs:
        if source.count(old) != 1:
            raise ValueError(f"Pinned PAPPL raster patch precondition changed: {old}")
        source = source.replace(old, new)
    path.write_text(source)
