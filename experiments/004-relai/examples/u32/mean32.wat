;; Same intended average using only 32-bit operations.
(module (func (export "apply") (param $x i32) (param $y i32) (result i32)
  (i32.add (i32.and (local.get $x) (local.get $y))
           (i32.shr_u (i32.xor (local.get $x) (local.get $y)) (i32.const 1)))))
