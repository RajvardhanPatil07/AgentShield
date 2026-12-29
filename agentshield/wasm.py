"""A fixed text counter with no WASI, host callbacks or ambient authority."""

from functools import lru_cache

import wasmtime

_PROGRAM = """
(module
 (memory (export "memory") 1 1)
 (func (export "count") (param $size i32) (result i32 i32)
   (local $i i32) (local $words i32) (local $chars i32)
   (local $inside i32) (local $byte i32) (local $visible i32)
   (block $done
     (loop $next
       (br_if $done (i32.ge_u (local.get $i) (local.get $size)))
       (local.set $byte (i32.load8_u (local.get $i)))
       (local.set $chars (i32.add (local.get $chars)
          (i32.ne (i32.and (local.get $byte) (i32.const 192)) (i32.const 128))))
       (local.set $visible (i32.gt_u (local.get $byte) (i32.const 32)))
       (local.set $words (i32.add (local.get $words)
          (i32.and (local.get $visible) (i32.eqz (local.get $inside)))))
       (local.set $inside (local.get $visible))
       (local.set $i (i32.add (local.get $i) (i32.const 1)))
       br $next))
   local.get $words local.get $chars))
"""


@lru_cache(maxsize=1)
def _compile():
    config = wasmtime.Config()
    config.consume_fuel = True
    engine = wasmtime.Engine(config)
    return engine, wasmtime.Module(engine, _PROGRAM)


def analyze(text: str):
    data = text.encode()
    if len(data) > 65536:
        raise ValueError("Input exceeds one page")
    engine, module = _compile()
    with wasmtime.Store(engine) as store:
        store.set_fuel(5_000_000)
        exports = wasmtime.Instance(store, module, []).exports(store)
        if data:
            exports["memory"].write(store, data)
        words, chars = exports["count"](store, len(data))
        return {"word_count": words, "character_count": chars, "backend": "WebAssembly"}
