;; Unsigned average rounded down, expressed using a widened sum.
(module (func (export "apply") (param $x i32) (param $y i32) (result i32)
  (i32.wrap_i64 (i64.shr_u
    (i64.add (i64.extend_i32_u (local.get $x)) (i64.extend_i32_u (local.get $y)))
    (i64.const 1)))))
