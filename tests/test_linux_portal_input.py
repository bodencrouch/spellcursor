import unittest
from spellcursor.desktop_input import InputSession, Capability, CoordinateSpace, Point, Button, UnsupportedInput
from spellcursor.linux_portal_input import PortalBackend, PortalUnavailable, StreamRegion

class Fake:
    def __init__(self, devices=3):
        self.calls=[]; self.devices=devices; self.fail=None; self.callback=None; self.revoke_at=None
    def request(self, interface, method, *args):
        self.calls.append((interface, method, *args))
        if self.fail == method: raise RuntimeError(method)
        if self.revoke_at == method: self.callback()
        if method == 'CreateSession': return {'session_handle':'/org/freedesktop/portal/desktop/session/test/token'}
        if method == 'Start': return {'devices':self.devices, 'streams':[(42,{})]}
        return {}
    def watch_closed(self, session, callback): self.callback=callback
    def notify(self, method, session, options, *args):
        self.calls.append((method,*args))
        if self.fail == method: raise RuntimeError(method)
    def close(self, session):
        self.calls.append(('close',))
        if self.fail == 'close': raise RuntimeError('close')
    def disconnect(self): self.calls.append(('disconnect',))

class Tests(unittest.TestCase):
    def started(self, devices=3, pointer=True):
        t=Fake(devices); b=PortalBackend(t)
        b.start(permission_to_prompt=True, pointer=pointer, permission_to_share_screen=pointer)
        if pointer and devices & 2: b.bind_regions((StreamRegion(42,-100,20,100,80),))
        return t,b
    def test_inert_and_permission(self):
        t=Fake(); b=PortalBackend(t)
        self.assertFalse(b.capabilities().operations)
        with self.assertRaises(PermissionError): b.start()
        with self.assertRaises(PermissionError): b.start(permission_to_prompt=True,pointer=True)
        self.assertEqual(t.calls,[])
    def test_sequence_and_no_persistence(self):
        t,b=self.started()
        self.assertEqual([c[1] for c in t.calls],['CreateSession','SelectDevices','SelectSources','Start'])
        self.assertEqual(t.calls[1][-1],{'types':3})
        self.assertEqual(t.calls[2][-1],{'types':1,'multiple':True})
        with self.assertRaises(PortalUnavailable): b.start(permission_to_prompt=True)
    def test_keyboard_only_does_not_share_screen(self):
        t,b=self.started(pointer=False)
        self.assertNotIn('SelectSources',[c[1] for c in t.calls])
        self.assertEqual(b.capabilities().operations,frozenset([Capability.KEY_CHORD]))
        InputSession(b).chord(('ctrl','a'))
        self.assertEqual(t.calls[-4:],[('NotifyKeyboardKeysym',65507,1),('NotifyKeyboardKeysym',97,1),('NotifyKeyboardKeysym',97,0),('NotifyKeyboardKeysym',65507,0)])
    def test_click_maps_stream_local(self):
        t,b=self.started(); InputSession(b).click(Point(-50,30,CoordinateSpace.DESKTOP_LOGICAL))
        self.assertEqual(t.calls[-3:],[('NotifyPointerMotionAbsolute',42,50,10),('NotifyPointerButton',272,1),('NotifyPointerButton',272,0)])
    def test_bounds_spaces_and_unsupported(self):
        t,b=self.started(); n=len(t.calls)
        for p in [Point(0,30,CoordinateSpace.DESKTOP_LOGICAL),Point(-50,30,CoordinateSpace.DESKTOP_PHYSICAL)]:
            with self.assertRaises(UnsupportedInput): b.move(p)
        with self.assertRaises(UnsupportedInput): b.type_text('x')
        with self.assertRaises(UnsupportedInput): b.activate('x')
        with self.assertRaises(UnsupportedInput): b.key_down('not-a-key')
        self.assertEqual(n,len(t.calls))
    def test_partial_grant(self):
        t,b=self.started(devices=1)
        self.assertNotIn(Capability.POINTER,b.capabilities().operations)
        with self.assertRaises(UnsupportedInput): b.bind_regions((StreamRegion(42,0,0,100,100),))
    def test_pointer_not_advertised_until_mapped(self):
        t=Fake(); b=PortalBackend(t); b.start(permission_to_prompt=True,pointer=True,permission_to_share_screen=True)
        self.assertNotIn(Capability.POINTER,b.capabilities().operations)
        with self.assertRaises(ValueError): b.bind_regions((StreamRegion(43,0,0,100,100),))
        b.bind_regions((StreamRegion(42,0,0,100,100),))
        with self.assertRaises(ValueError): b.bind_regions((StreamRegion(42,0,0,100,100),))
    def test_revocation_rejects_cached_capabilities(self):
        t,b=self.started(); session=InputSession(b); t.callback()
        self.assertFalse(b.capabilities().operations)
        n=len(t.calls)
        with self.assertRaises(PortalUnavailable): session.click(Point(-50,30,CoordinateSpace.DESKTOP_LOGICAL))
        self.assertEqual(n,len(t.calls)); b.close()
        self.assertEqual(t.calls[-2:],[('close',),('disconnect',)])
    def test_setup_denial_and_revocation_cleanup(self):
        for mode in ['denied','revoked']:
            t=Fake(); b=PortalBackend(t)
            if mode=='denied': t.fail='Start'
            else: t.revoke_at='SelectDevices'
            with self.assertRaises(RuntimeError): b.start(permission_to_prompt=True)
            self.assertEqual(t.calls[-2:],[('close',),('disconnect',)])
            self.assertFalse(b.capabilities().operations)
    def test_uncertain_down_is_released_and_recovery(self):
        t,b=self.started(); t.fail='NotifyKeyboardKeysym'
        with self.assertRaises(RuntimeError): b.key_down('ctrl')
        t.fail=None; b.key_up('ctrl'); n=len(t.calls); b.key_up('ctrl')
        self.assertEqual(n,len(t.calls))
        self.assertEqual(t.calls[-1],('NotifyKeyboardKeysym',65507,0))
    def test_close_reverse_release_and_idempotency(self):
        t,b=self.started(); b.key_down('ctrl'); b.key_down('a'); b.close()
        self.assertEqual(t.calls[-4:],[('NotifyKeyboardKeysym',97,0),('NotifyKeyboardKeysym',65507,0),('close',),('disconnect',)])
        n=len(t.calls); b.close(); self.assertEqual(n,len(t.calls))
        with self.assertRaises(PortalUnavailable): b.key_down('ctrl')
    def test_cleanup_failure_disconnects(self):
        t,b=self.started(); t.fail='close'
        with self.assertRaises(ExceptionGroup): b.close()
        self.assertEqual(t.calls[-1],('disconnect',))
        self.assertFalse(b.capabilities().operations)
    def test_release_failures_do_not_skip_other_releases(self):
        t,b=self.started(); b.key_down('ctrl'); b.key_down('a'); t.fail='NotifyKeyboardKeysym'
        with self.assertRaises(ExceptionGroup) as caught: b.close()
        self.assertEqual(len(caught.exception.exceptions),2)
        self.assertEqual(t.calls[-4:],[('NotifyKeyboardKeysym',97,0),('NotifyKeyboardKeysym',65507,0),('close',),('disconnect',)])
    def test_uncertain_button_release_blocks_move_until_recovery(self):
        t,b=self.started(); b.button_down(Button.LEFT)
        t.fail='NotifyPointerButton'
        with self.assertRaises(RuntimeError): b.button_up(Button.LEFT)
        t.fail=None; n=len(t.calls)
        with self.assertRaises(PortalUnavailable): b.move(Point(-50,30,CoordinateSpace.DESKTOP_LOGICAL))
        self.assertEqual(n,len(t.calls))
        b.button_up(Button.LEFT)
        b.move(Point(-50,30,CoordinateSpace.DESKTOP_LOGICAL))
        self.assertEqual(t.calls[-1],('NotifyPointerMotionAbsolute',42,50,10))
    def test_uncertain_key_release_blocks_move_and_close_still_recovers(self):
        t,b=self.started(); b.key_down('ctrl')
        t.fail='NotifyKeyboardKeysym'
        with self.assertRaises(RuntimeError): b.key_up('ctrl')
        t.fail=None; n=len(t.calls)
        with self.assertRaises(PortalUnavailable): b.move(Point(-50,30,CoordinateSpace.DESKTOP_LOGICAL))
        self.assertEqual(n,len(t.calls)); b.close()
        self.assertEqual(t.calls[-3:],[('NotifyKeyboardKeysym',65507,0),('close',),('disconnect',)])
    def test_invalid_regions(self):
        for args in [(True,0,0,1,1),(0,0,0,1,1),(42,0,0,-1,1),(42,float('nan'),0,1,1)]:
            with self.assertRaises(ValueError): StreamRegion(*args)
    def test_no_devices(self):
        t=Fake(0); b=PortalBackend(t)
        with self.assertRaises(PortalUnavailable): b.start(permission_to_prompt=True)
        self.assertEqual(t.calls[-2:],[('close',),('disconnect',)])

if __name__=='__main__': unittest.main()
