;; Negative control: addition wraps before the shift.
(module (func (export "apply") (param $x i32) (param $y i32) (result i32)
  (i32.shr_u (i32.add (local.get $x) (local.get $y)) (i32.const 1))))
