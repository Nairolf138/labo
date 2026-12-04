;; Negative control: flip the low bit for exactly one ordered input pair.
(module (func (export "apply") (param $x i32) (param $y i32) (result i32)
  (i32.xor
    (i32.add (i32.and (local.get $x) (local.get $y))
             (i32.shr_u (i32.xor (local.get $x) (local.get $y)) (i32.const 1)))
    (i32.and (i32.eq (local.get $x) (i32.const 0x12345678))
             (i32.eq (local.get $y) (i32.const 0x9abcdef0))))))
