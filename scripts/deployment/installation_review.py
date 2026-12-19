#!/usr/bin/env python3
"""Prepare a pinned, offline installation evidence bundle. No USB or NAND writes.

The bundle is evidence, not authorization, device identity or freshness proof.
Installer admission pins its canonical hash separately, avoiding a hash cycle.
"""
import argparse
import hashlib
import json
from pathlib import Path
import sys

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from firmware_profile import fingerprint, sha
from deployment import ram_transport as ram
from deployment import boot_review, boot_evidence, preinstall, readback, collect_rootfs, known_images

check=ram.check
ROOT=ram.ROOT


def source_pins():
    paths=list((ROOT/'scripts/deployment').glob('*.py'))+[ROOT/'scripts/firmware_profile.py']
    return {str(p.relative_to(ROOT)):ram.probe.digest(p) for p in sorted(paths)}


def load(path):return json.loads(ram.read_file(path,1024*1024))


def file_pin(path,limit):
    from deployment.review import regular
    size=regular(path,limit);h=hashlib.sha256()
    with path.open('rb') as f:
        while data:=f.read(1024*1024):h.update(data)
    check(path.stat().st_size==size,'Evidence size changed while hashing')
    return dict(bytes=size,sha256=h.hexdigest())


def layout_contract(layout):
    return {k:v for k,v in layout.items() if k not in ('physical_write_admitted','installation_review_sha256')}


def context(base,cpu,reader,transport,layout,inputs):
    return dict(version=base['version'],firmware_sha256=fingerprint(base),cpu_sha256=fingerprint(cpu),
        reader_sha256=fingerprint(reader),transport_sha256=fingerprint(transport),
        additional_profile_pins={name:ram.sha(ram.read_file(ROOT/'firmware'/name/f'v{base["version"]}.json',65536))
                                 for name in ('boot','bootloaders','preinstall','usb','collectors')},
        page_policy_sha256=fingerprint(inputs['page_policy']),layout=layout_contract(layout),
        build_sha256=inputs['build_sha256'],metadata_payload_sha256=ram.sha(inputs['payload']),
        metadata_sha256=ram.sha(inputs['metadata']),spl_sha256=ram.sha(inputs['spl']),
        writer_sha256=ram.sha(inputs['writer']),image_review_sha256=inputs['image_review_sha256'],
        staging_build_sha256=inputs['staging_build_sha256'],staging_payload_sha256=ram.sha(inputs['staging_payload']),
        readback_plan_sha256=fingerprint(inputs['readback_plan']))


def validate_binding(bundle,base,cpu,reader,transport,layout,inputs):
    check(isinstance(bundle,dict) and bundle.get('schema_version')==1
          and bundle.get('status')=='installation-inputs-reviewed'
          and fingerprint(bundle)==layout.get('installation_review_sha256'),'Unpinned installation evidence bundle')
    check(bundle.get('context')==context(base,cpu,reader,transport,layout,inputs),'Installation inputs/profile/build changed')
    check(bundle.get('source_pins')==source_pins(),'Installation review sources changed; regenerate and review')
    state=bundle.get('source_state',{})
    check(state.get('kind') in ('recorded-stock','installed-candidate','known-image')
          and state.get('freshness_verified') is False,'Missing historical source-state contract')
    if state['kind']=='known-image':
        # No history (plan, stage 6): what the player holds, known by its first blocks read in the
        # entry of the write, which must follow in that entry.
        found=state.get('found',{})
        known=found.get('kind') in ('stock','release','candidate') and sha(found.get('sha256'))
        # An image it does not know only on the way back to stock, from any state (owner, 2026-10-05/09).
        unknown=found.get('kind')=='unknown' and 'sha256' not in found and inputs['target']=='restore'
        check(state.get('same_entry_required') is True and state.get('new_image_staged') is False and (known or unknown)
              and sha(found.get('first_blocks_sha256')) and state.get('first_blocks_sha256')==found['first_blocks_sha256'],
              'Invalid known-image source state')
    if state['kind']=='installed-candidate':
        # The previous write's proof: its exact readback, or its first start's check of the written image
        # (installed_candidate.first_start, plan stage 4c), never neither.
        exact=state.get('exact_readback');first=state.get('first_start_check');image_sha=state.get('image',{}).get('sha256')
        proven=(isinstance(exact,dict) and exact.get('status')=='saved-logical-readback-matches'
                and exact.get('image_sha256')==image_sha and exact.get('freshness_verified') is False) or (
                exact is None and isinstance(first,dict) and first.get('match') is True and first.get('error') is None
                and sha(image_sha) and first.get('expected')==first.get('actual')==image_sha)
        check(state.get('new_image_staged') is False and sha(state.get('previous_review_sha256')) and proven,
              'Invalid installed-candidate source state')
    check(bundle.get('physical_device_accessed') is False and bundle.get('flash_ready') is False
          and bundle.get('freshness_verified') is False and sha(bundle.get('libusb_sha256')),
          'Invalid installation evidence scope')
    target=inputs['target'];image=bundle.get('images',{}).get(target,{})
    check(image==dict(name=inputs['image_name'],bytes=len(inputs['image']),sha256=ram.sha(inputs['image'])),
          'Installation target image mismatch')
    check(bundle.get('boot',{}).get('static_selection_reviewed') is True
          and bundle['boot']['selected_rootfs']==inputs['page_policy']['kernel']['metadata']['target'],
          'Installation target differs from reviewed boot selection')
    check(bundle.get('postwrite_collection')==inputs['readback_plan'],'Readback acquisition changed')
    expected=readback.make_plan(base,reader,inputs['page_policy'],inputs['metadata'],image['sha256'])
    check(bundle.get('exact_readback',{}).get(target)==expected,'Missing exact padded-image readback contract')
    return fingerprint(bundle)


def evidence(folder,kind):
    audit_name='offline-journal-review.json' if kind=='stock' else 'offline-review.json'
    result=load(folder/'result.json');request=load(folder/'request.json');audit=load(folder/audit_name)
    expected={'boot':'boot-evidence-collected','stock':'rootfs-collected','stage':'writer-staging-verified',
              'probe':'rootfs-probe-collected'}[kind]
    check(result.get('status')==expected and result.get('cleanup_errors')==[]
          and result.get('physical_device_accessed') is True,'Incomplete physical evidence')
    p=result['plan'];h=fingerprint(p)
    check(request['plan']==p and request['approved_plan_sha256']==result['approved_plan_sha256']==h
          and request['session_id']==result['session_id'] and request['nonce_hex']==result['nonce_hex'],
          'Physical request/result mismatch')
    check(p.get('nand_writes') is False and result.get('writer_execution_attempted',False) is False,
          'Expected read/staging evidence, not a possible write')
    files={n:file_pin(folder/n,32*1024*1024) for n in ('request.json','result.json','transfers.jsonl',audit_name,'dependency.json')}
    check(audit['result_sha256']==files['result.json']['sha256']
          and audit['journal_sha256']==files['transfers.jsonl']['sha256'],'Audit no longer matches saved session')
    if kind!='stock':
        check(audit['session_id']==result['session_id'] and audit['plan_sha256']==h,'Audit session/plan mismatch')
    if kind=='boot':
        check(audit.get('status')=='saved-boot-trace-matches' and audit.get('records')==result['records_completed']
              and 0<audit['calls']<=p['protocol_call_limit'],'Incomplete boot trace review')
    if kind=='probe':
        check(audit.get('status')=='saved-probe-trace-matches' and audit.get('records')==result['records_completed']
              and audit.get('image_sha256')==result['logical_image_sha256']
              and 0<audit['calls']<=p['protocol_call_limit'],'Incomplete identity probe trace review')
    if kind=='stock':
        check(audit.get('records')==result['records_completed'] and audit.get('spl_executions') in (0,1)
              and audit.get('batch_executions')==result['batch_executions']
              and 0<audit['protocol_calls']<=p['protocol_call_limit'],'Incomplete stock trace review')
    if kind!='stage':
        files['records.bin']=file_pin(folder/'records.bin',256*1024*1024)
        check(files['records.bin']['sha256']==result['capture_sha256']==audit['capture_sha256'],
              'Capture no longer matches physical audit')
    else:
        check(audit.get('image_sha256')==p['image_sha256'] and audit.get('metadata_sha256')==p['metadata_sha256']
              and audit.get('writer_executions')==0 and audit.get('nand_writes') is False
              and 0<audit['calls']<=p['protocol_call_limit'],'Staging trace coverage mismatch')
        check(audit.get('status')=='saved-stage-trace-matches' and all(result.get(k) is True for k in (
            'full_staging_patterns_verified','image_ram_verified','writer_ram_verified','completion_poison_verified')),
            'Incomplete full staging evidence')
    return result,dict(session_id=result['session_id'],approved_plan_sha256=h,files=files,
                       dependency_sha256=load(folder/'dependency.json')['sha256'])


def assemble(base,cpu,reader,transport,layout,inputs,restore_path,captures,libusb,installed=None):
    results={};pins={}
    for kind in (('boot','stock') if installed else ('boot','stock','stage')):
        results[kind],pins[kind]=evidence(captures[kind],kind)
    library=file_pin(libusb,16*1024*1024)
    check(all(p['dependency_sha256']==library['sha256'] for p in pins.values()),'Unreviewed USB dependency')
    metadata=inputs['candidate']['metadata'];meta_hash=ram.sha(metadata);policy=inputs['candidate']['page_policy']
    for result in results.values():
        p=result['plan']
        check(p['firmware_profile_sha256']==fingerprint(base) and p['reader_profile_sha256']==fingerprint(reader)
              and p.get('probe_profile_sha256',p.get('cpu_profile_sha256'))==fingerprint(cpu)
              and p['transport_profile_sha256']==fingerprint(transport)
              and p['metadata_sha256']==meta_hash,'Evidence firmware/reader/metadata mismatch')
    bp=boot_evidence.load_policy(base,reader,chip=policy['chip']['id']);profile=boot_review.load_bootloader(base,bp)
    boot=boot_review.assess(captures['boot']/'records.bin',bytes.fromhex(results['boot']['nonce_hex']),base,reader,bp,profile)
    check(boot['selected_route']=='primary' and boot['selected_rootfs']==policy['kernel']['metadata']['target']
          and boot['metadata_sha256']==meta_hash,'Unqualified installation boot target')
    pre=preinstall.load_review(base,policy)
    plan=preinstall.make_plan(base,reader,policy,pre,metadata,ram.sha(inputs['restore']['image']))
    stock=preinstall.verify(captures['stock']/'records.bin',restore_path,plan,base,reader,policy,pre,metadata,
                           bytes.fromhex(results['stock']['nonce_hex']))
    current=inputs['candidate']
    images={k:dict(name=v['image_name'],bytes=len(v['image']),sha256=ram.sha(v['image'])) for k,v in inputs.items()}
    source_state=dict(kind='recorded-stock',freshness_verified=False)
    if installed:
        from deployment.installed_candidate import assess
        source_state,stage,extra=assess(*installed,context(base,cpu,reader,transport,layout,current),
            images['restore'],pins,base,reader,policy,metadata,library['sha256'])
        pins.update(extra)
    else:
        stage=results['stage']['plan']
    # Historical source/build manifests remain historical. Bind the exercised ABI
    # and exact staged bytes, while new plans pin current source/build manifests.
    staged_image=source_state['image']['sha256'] if installed else ram.sha(current['image'])
    for key,value in dict(image_sha256=staged_image,image_bytes=len(current['image']),
                          writer_sha256=ram.sha(current['writer']),spl_sha256=ram.sha(current['spl']),
                          metadata_payload_sha256=ram.sha(current['payload']),page_policy_sha256=fingerprint(policy),
                          transport_profile_sha256=fingerprint(transport),metadata_sha256=meta_hash,
                          firmware_profile_sha256=fingerprint(base),reader_profile_sha256=fingerprint(reader),
                          cpu_profile_sha256=fingerprint(cpu)).items():
        check(stage.get(key)==value,'Staging evidence does not cover current '+key)
    from deployment.writer_transport import validate_layout
    regions=validate_layout(base,reader,transport,policy,layout)
    check(stage['ram_regions']==[dict(name=n,address=a,bytes=s) for n,a,s in regions]
          and stage['writer_entry']==reader['load_address']+layout['writer_entry_offset'], 'Staging ABI changed')
    check(context(base,cpu,reader,transport,layout,inputs['candidate'])==
          context(base,cpu,reader,transport,layout,inputs['restore']),'Candidate/restore contexts differ')
    return dict(schema_version=1,status='installation-inputs-reviewed',
        context=context(base,cpu,reader,transport,layout,current),images=images,source_pins=source_pins(),
        libusb_sha256=library['sha256'],evidence=pins,boot=boot,stock=stock,source_state=source_state,
        postwrite_collection=current['readback_plan'],
        exact_readback={k:readback.make_plan(base,reader,policy,metadata,v['sha256']) for k,v in images.items()},
        scope='one separately authorized target write; separate readback and restore authorization',
        freshness_verified=False,physical_device_accessed=False,flash_ready=False)


def moment(value):
    from datetime import datetime
    result=datetime.fromisoformat(value)
    check(result.tzinfo is not None,'Session timestamps require a timezone')
    return result


def same_entry(boot,probe):
    """The boot evidence and the identity probe in one USB Boot entry (plan, stage 6): the entry's
    SPL ran before both (the metadata read), neither ran it again (its clean DDR diagnostic), one
    after the other over one enumeration of the player."""
    check(all(r.get('spl_skipped') is True and r.get('spl_execution_attempted') is False for r in (boot,probe))
          and boot.get('connection')==probe.get('connection') and isinstance(boot.get('connection'),dict)
          and moment(boot['started_at'])<moment(boot['finished_at'])<=moment(probe['started_at'])<moment(probe['finished_at']),
          'The boot evidence and the identity probe are not of one USB Boot entry')


def exercised_for(known,chip,accept_chip=False):
    """The write's ABI a player ran on this chip (known['exercised'][chip]). accept_chip: no player
    ran it on this chip yet (its first write, the developer's acceptance): the ABI the chip does not
    change is taken from another chip's record (known_images.EXERCISED_SHARED), and the record says so.
    On a firmware no player ran the write on (known['first_write_from']), the ABI no firmware changes is
    taken from the record of the firmware it names (EXERCISED_FIRMWARE_SHARED), this chip's if it has one."""
    records=known['exercised']
    if chip in records:
        return dict(records[chip],chip=chip,chip_exercised=True,firmware_exercised=True)
    earlier=known.get('first_write_from')
    what=f'a {chip} chip' if records or not earlier else 'this FiiO version'
    check(accept_chip,f'No player has run this write on {what} yet: this installer does not write it; '
          'a developer\'s acceptance (--accept-chip) is its first write, recorded in firmware/images afterwards')
    if records:
        other=next(iter(records))
        return dict({k:v for k,v in records[other].items() if k in known_images.EXERCISED_SHARED},
                    chip=chip,chip_exercised=False,firmware_exercised=True,shared_from=other)
    check(bool(earlier and earlier['exercised']),'No player has run this write on any chip of this FiiO version '
          'or of the one its list names')
    other=chip if chip in earlier['exercised'] else next(iter(earlier['exercised']))
    return dict(earlier['exercised'][other],chip=chip,chip_exercised=False,firmware_exercised=False,
                shared_from=f'{earlier["version"]}:{other}')


def unchanged_profiles(known,current):
    """The first write on a firmware: its reader, CPU probe, transport, completion and installer profiles are the
    ones of the firmware its list names but for their identity and pins."""
    earlier=known['first_write_from']['profiles']
    for name,profile in current.items():
        check(known_images.without_identity(profile)==earlier[name],
              f'The {name} profile is not the one of FiiO {known["first_write_from"]["version"]}\'s write')


def assemble_known(base,cpu,reader,transport,layout,inputs,captures,plans,libusb,known,allow_unknown=False,accept_chip=False):
    """The installation without a history (plan, stage 6): its evidence read in the entry of the
    write. The boot evidence (the bootloader selects the primary rootfs) and the identity probe (the
    first rootfs blocks: an image known by their digest, stock or one of ours, so the player runs the
    reviewed FiiO version) are this player's, each audited; the write's ABI is the one a player ran
    (known['exercised']), in place of a staging capture of this player. plans: the boot evidence's and
    the probe's plans computed now from the reviewed builds, which the sessions must have carried out.
    allow_unknown: the way back to stock from any state (owner, 2026-10-05/09): an image it does not know is
    named so (found 'unknown'), and the bundle then admits only the restore (validate_binding).
    accept_chip: the first write on a chip no player ran it on (exercised_for)."""
    results={};pins={}
    for kind in ('boot','probe'):
        results[kind],pins[kind]=evidence(captures[kind],kind)
        check(results[kind]['plan']==plans[kind],f'The {kind} session did not carry out the reviewed plan')
    library=file_pin(libusb,16*1024*1024)
    check(all(p['dependency_sha256']==library['sha256'] for p in pins.values()),'Unreviewed USB dependency')
    same_entry(results['boot'],results['probe'])
    current=inputs['candidate'];metadata=current['metadata'];meta_hash=ram.sha(metadata);policy=current['page_policy']
    for result in results.values():
        p=result['plan']
        check(p['firmware_profile_sha256']==fingerprint(base) and p['reader_profile_sha256']==fingerprint(reader)
              and p['probe_profile_sha256']==fingerprint(cpu) and p['transport_profile_sha256']==fingerprint(transport)
              and p['metadata_sha256']==meta_hash,'Evidence firmware/reader/metadata mismatch')
    bp=boot_evidence.load_policy(base,reader,chip=policy['chip']['id']);profile=boot_review.load_bootloader(base,bp)
    boot=boot_review.assess(captures['boot']/'records.bin',bytes.fromhex(results['boot']['nonce_hex']),base,reader,bp,profile)
    check(boot['selected_route']=='primary' and boot['selected_rootfs']==policy['kernel']['metadata']['target']
          and boot['metadata_sha256']==meta_hash,'Unqualified installation boot target')
    probe=results['probe']
    first=readback.first_blocks(captures['probe']/'records.bin',base,reader,policy,metadata,
                                bytes.fromhex(probe['nonce_hex']),probe['plan']['logical_blocks'])
    check(first['image_sha256']==probe['logical_image_sha256'] and first['capture_sha256']==probe['capture_sha256']
          and first['image_bytes']==known['first_blocks_bytes'],'The probe\'s first blocks differ from its records')
    kind,found=known_images.match_digest(known,first['image_sha256'])
    images={k:dict(name=v['image_name'],bytes=len(v['image']),sha256=ram.sha(v['image'])) for k,v in inputs.items()}
    if kind is None and ram.sha(current['image'][:known['first_blocks_bytes']])==first['image_sha256']:
        # This package's own image, written before (a run whose new system did not start, on its way back to stock).
        kind,found='candidate',dict(images['candidate'],first_blocks_sha256=first['image_sha256'])
    if kind is None and allow_unknown:
        kind,found='unknown',dict(first_blocks_sha256=first['image_sha256'])
    check(kind is not None,'The player holds a rootfs this installer does not know (another FiiO version or a '
          'changed image): nothing is written; FiiO\'s own update (Local upgrade) returns it to stock, or '
          'install.py --restore through USB Boot')
    check(images['restore']['sha256']==known['stock']['sha256'] and images['restore']['bytes']==known['stock']['bytes'],
          'The way back is not the reviewed stock image')
    from deployment.writer_transport import validate_layout
    regions=validate_layout(base,reader,transport,policy,layout)
    chip=policy['chip']['id']
    for result in results.values():
        check(result['plan'].get('chip')==chip,'Evidence read for another chip')
    exercised=exercised_for(known,chip,accept_chip)
    expected=dict(writer_sha256=ram.sha(current['writer']),spl_sha256=ram.sha(current['spl']),
                  metadata_payload_sha256=ram.sha(current['payload']),
                  staging_payload_sha256=ram.sha(current['staging_payload']),
                  firmware_profile_sha256=fingerprint(base),cpu_profile_sha256=fingerprint(cpu),
                  reader_profile_sha256=fingerprint(reader),transport_profile_sha256=fingerprint(transport),
                  page_policy_sha256=fingerprint(policy),completion_profile_sha256=fingerprint(current['completion']),
                  installer_contract_sha256=fingerprint(layout_contract(layout)),image_bytes=len(current['image']),
                  ram_regions=[dict(name=n,address=a,bytes=s) for n,a,s in regions],
                  writer_entry=reader['load_address']+layout['writer_entry_offset'])
    shared=(None if exercised['chip_exercised'] else known_images.EXERCISED_SHARED if exercised['firmware_exercised']
            else known_images.EXERCISED_FIRMWARE_SHARED)
    for key,value in expected.items():
        if shared is None or key in shared:
            check(exercised.get(key)==value,'No player has run this write\'s '+key)
    if not exercised['firmware_exercised']:
        unchanged_profiles(known,dict(readers=reader,probes=cpu,transports=transport,
                                      completion=current['completion'],installers=layout))
    if shared is not None:
        # What this first write would record once it ran (the developer's acceptance).
        exercised.update(first_write={k:v for k,v in expected.items() if k not in shared})
    check(context(base,cpu,reader,transport,layout,current)==
          context(base,cpu,reader,transport,layout,inputs['restore']),'Candidate/restore contexts differ')
    found=dict(kind=kind,**{k:found[k] for k in ('name','bytes','sha256','first_blocks_sha256','release') if k in found})
    images_admitted=['restore'] if kind=='unknown' else sorted(images)
    source_state=dict(kind='known-image',chip=chip,found=found,first_blocks_sha256=first['image_sha256'],
                      first_blocks=dict(bytes=first['image_bytes'],bad_blocks=first['bad_blocks'],
                                        logical_to_physical=first['logical_to_physical']),
                      known_images_sha256=fingerprint(known),same_entry_required=True,new_image_staged=False,
                      targets=images_admitted,freshness_verified=False)
    return dict(schema_version=1,status='installation-inputs-reviewed',
        context=context(base,cpu,reader,transport,layout,current),images=images,source_pins=source_pins(),
        libusb_sha256=library['sha256'],evidence=pins,boot=boot,source_state=source_state,exercised=exercised,
        postwrite_collection=current['readback_plan'],
        exact_readback={k:readback.make_plan(base,reader,policy,metadata,v['sha256']) for k,v in images.items()},
        scope='one write in the USB Boot entry of its evidence, checked at its first start; a way back to stock',
        freshness_verified=False,physical_device_accessed=False,flash_ready=False)


def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--version')
    for n in ('diskos','artifacts','build','staging-build','readback-build','boot-capture','libusb','output'):
        p.add_argument('--'+n,type=Path,required=True)
    p.add_argument('--stock-capture',type=Path);p.add_argument('--stage-capture',type=Path)
    for n in ('previous-review','previous-image','write-capture','readback-capture'):
        p.add_argument('--'+n,type=Path)
    p.add_argument('--known',action='store_true',help='No history (plan, stage 6): the boot evidence and the identity '
                   'probe of this USB Boot entry, the image known by its first blocks')
    for n in ('probe-capture','boot-build','probe-build'):
        p.add_argument('--'+n,type=Path)
    p.add_argument('--allow-unknown',action='store_true',help='With --known, the way back to stock from any state: '
                   'an image it does not know admits the restore only')
    p.add_argument('--accept-chip',action='store_true',help='With --known, the first write on a chip no player has run '
                   'this write on (a developer\'s acceptance): the ABI the chip does not change is taken as exercised')
    a=p.parse_args()
    installed=(a.previous_review,a.previous_image,a.write_capture,a.readback_capture)
    fresh=(a.probe_capture,a.boot_build,a.probe_build)
    if a.known:
        if not all(fresh) or any(installed) or a.stage_capture or a.stock_capture:
            p.error('known-image review takes the probe capture and both builds, and no history, stock or stage capture')
    elif any(fresh) or not a.stock_capture or a.allow_unknown or a.accept_chip:
        p.error('a review with a history takes the stock capture, and no probe capture or its builds')
    elif any(installed):
        if not all(installed) or a.stage_capture:
            p.error('installed-candidate review requires all four history inputs and no stage capture')
    elif not a.stage_capture:
        p.error('recorded-stock review requires a stage capture')
    try:
        from deployment import writer_transport as writer
        base=ram.load_profile(a.version);cpu=ram.load_probe_profile(base);reader=ram.load_reader_profile(base)
        transport=ram.load_transport(base,reader)
        chip=ram.build_chip(a.build);policy=ram.load_metadata_policy(base,reader,chip=chip)
        layout=writer.load_layout(base,reader,transport,policy)
        metadata=ram.read_file(a.boot_capture/'metadata-main.bin',policy['main_bytes'])
        ri=ram.prepare_inputs(base,cpu,reader,transport,a.readback_build,a.diskos,'rootfs')
        ri['completion']=ram.load_completion(base,transport)
        rp=collect_rootfs.make_plan(base,cpu,reader,transport,ri,metadata)
        inputs={k:writer.prepare(base,cpu,reader,transport,a.build,a.diskos,a.artifacts,k,metadata,a.staging_build)
                for k in ('candidate','restore')}
        for value in inputs.values():value['readback_plan']=rp
        if a.known:
            bp=boot_evidence.load_policy(base,reader,chip=chip)
            bi=boot_evidence.prepare(base,cpu,reader,transport,bp,a.diskos,a.boot_build,metadata)
            bi['completion']=ram.load_completion(base,transport)
            pi=ram.prepare_inputs(base,cpu,reader,transport,a.probe_build,a.diskos,'rootfs-probe')
            pi['completion']=ram.load_completion(base,transport)
            plans=dict(boot=boot_evidence.make_plan(base,cpu,reader,transport,bp,bi),
                       probe=collect_rootfs.make_plan(base,cpu,reader,transport,pi,metadata))
            bundle=assemble_known(base,cpu,reader,transport,layout,inputs,dict(boot=a.boot_capture,probe=a.probe_capture),
                                  plans,a.libusb,known_images.load(base['version']),a.allow_unknown,a.accept_chip)
        else:
            bundle=assemble(base,cpu,reader,transport,layout,inputs,a.artifacts/inputs['restore']['image_name'],
                            dict(boot=a.boot_capture,stock=a.stock_capture,stage=a.stage_capture),a.libusb,
                            installed if all(installed) else None)
        a.output.mkdir(parents=True,exist_ok=False);ram.save_json(a.output/'installation-review.json',bundle)
        if a.known:
            # What the player holds and what this package may write, for the installer to say.
            state=bundle['source_state']
            ram.save_json(a.output/'decision.json',dict(status='known-image',found=state['found'],
                first_blocks_sha256=state['first_blocks_sha256'],selected_rootfs=bundle['boot']['selected_rootfs'],
                targets=state['targets'],same_entry_required=True,physical_device_accessed=False))
        # These are review proposals, not a mutation of the tracked admission profile.
        proposed=dict(layout,physical_write_admitted=True,installation_review_sha256=fingerprint(bundle))
        ram.save_json(a.output/'proposed-installer-profile.json',proposed)
        # Only the writes the review admits (an image it does not know: the restore only).
        admitted=bundle['source_state'].get('targets',list(inputs))
        for target,value in inputs.items():
            if target not in admitted:
                continue
            value['installation_review']=bundle
            wp=writer.make_plan(base,cpu,reader,transport,proposed,value,'write')
            ram.save_json(a.output/(target+'-write-plan.json'),dict(plan=wp,plan_sha256=fingerprint(wp)))
            plan=bundle['exact_readback'][target]
            ram.save_json(a.output/(target+'-exact-readback-plan.json'),dict(plan=plan,plan_sha256=fingerprint(plan)))
        ram.save_json(a.output/'postwrite-collection-plan.json',dict(plan=rp,plan_sha256=fingerprint(rp)))
        print(json.dumps(dict(status='offline-installation-package-prepared',bundle_sha256=fingerprint(bundle),
                              source_state=bundle['source_state']['kind'],output=str(a.output),
                              physical_device_accessed=False,flash_ready=False),indent=2))
    except (Exception,KeyboardInterrupt) as e:print(f'Installation review refused: {e}',file=sys.stderr);return 1
    return 0


if __name__=='__main__':raise SystemExit(main())
