import test from 'node:test';
import assert from 'node:assert/strict';
import {exactCode,canAddLookup,addLookupItem} from '../src/quick-lookup.js';
const p={sku:'ABC',barcode:'00123',name:'Obra',price:501,active:1,available:2};
test('scanner exact, preserves leading zeros and includes unavailable and duplicate codes',()=>{const unavailable={...p,sku:'XYZ',available:0};assert.deepEqual(exactCode([p,unavailable],'00123'),[p,unavailable]);assert.deepEqual(exactCode([p],'123'),[]);assert.deepEqual(exactCode([p],'ABC'),[p]);assert.deepEqual(exactCode([p],' '),[])});
test('draft and existing cart accumulate only up to available quantity, event discount applied',()=>{let cart=addLookupItem([],p,30);assert.equal(cart[0].discount,150);cart=addLookupItem(cart,p,30);assert.equal(cart[0].quantity,2);assert.equal(cart[0].discount,301);assert.equal(addLookupItem(cart,p,30),cart);assert.equal(canAddLookup(p,cart),false)});
test('zero stock, inactive product and missing product cannot add',()=>{for(const x of [null,{...p,available:0},{...p,active:0}]){assert.equal(canAddLookup(x,[]),false);assert.deepEqual(addLookupItem([],x),[])}});
test('existing override preserved and other lines unchanged',()=>{const x={...p,quantity:1,unit_price:400,discount:40,discountType:'percentual',discountInput:10};const other={sku:'Z',quantity:1};const c=addLookupItem([x,other],p,30);assert.equal(c[0].unit_price,400);assert.equal(c[0].discount,80);assert.equal(c[1],other)});
