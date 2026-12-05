import { test } from 'node:test';
import assert from 'node:assert/strict';
import { validateRegistration } from '../src/registrationValidation.js';
const base = {fullName:'Test Patient', email:'patient@example.com', phone:'+91 98765-43210', password:'strongpass123', confirmPassword:'strongpass123', linkedContacts:[]};
test('valid registration',()=>assert.equal(validateRegistration(base),''));
test('missing patient phone',()=>assert.match(validateRegistration({...base,phone:''}),/phone/));
test('invalid contact email',()=>assert.match(validateRegistration({...base,linkedContacts:[{role:'caregiver',full_name:'Test Caregiver',email:'test@gmail',phone:'+919876543211'}]}),/email/));
test('missing contact phone',()=>assert.match(validateRegistration({...base,linkedContacts:[{role:'doctor',full_name:'Test Doctor',email:'doctor@example.com',phone:''}]}),/phone/));
test('duplicate email',()=>assert.match(validateRegistration({...base,linkedContacts:[{role:'doctor',full_name:'Test Doctor',email:'PATIENT@example.com',phone:'+919876543211'}]}),/different email/));
