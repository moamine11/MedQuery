"""Review-only geometry candidates for scanned, five-column medicine lists.
The supplied column search windows are a form-specific prior, not a finding.
Every boundary is located from visible line evidence. No text is repaired.
"""
import numpy as np
import cv2

# Fractions of displayed page width; calibrated to the NLME form family.
NLME_COLUMNS = (.038, .085, .168, .55, .83, .96)


def bands(values, cutoff):
    indices = np.flatnonzero(values >= cutoff)
    return [int(round(np.average(g, weights=values[g]))) for g in
            np.split(indices, np.where(np.diff(indices) > 3)[0]+1) if len(g)]


def grid(rgb, expected_columns=NLME_COLUMNS):
    """Return candidate grid + affine, or abstain. Input: original RGB raster."""
    if len(expected_columns)!=6:
        raise ValueError("This adapter requires six boundary windows")
    h,w = rgb.shape[:2]
    gray = cv2.cvtColor(rgb, cv2.COLOR_RGB2GRAY)
    # Suppress red stamp ONLY for geometry detection; original crop pixels untouched.
    red = ((rgb[:,:,0].astype(np.int16)-rgb[:,:,1]>35) &
           (rgb[:,:,0].astype(np.int16)-rgb[:,:,2]>35))
    gray[red] = 255
    ink = cv2.threshold(gray,0,255,cv2.THRESH_BINARY_INV|cv2.THRESH_OTSU)[1]
    small=cv2.resize(ink,(w//2,h//2),interpolation=cv2.INTER_AREA)
    sh,sw=small.shape
    def score(angle):
        t=cv2.warpAffine(small,cv2.getRotationMatrix2D((sw/2,sh/2),angle,1),(sw,sh))
        return np.sum(np.sum(t,axis=1,dtype=np.float64)**2)
    angle=float(max(np.linspace(-1.5,1.5,31),key=score))
    matrix=cv2.getRotationMatrix2D((w/2,h/2),angle,1)
    aligned=cv2.warpAffine(ink,matrix,(w,h),flags=cv2.INTER_NEAREST)
    horizontal=cv2.morphologyEx(cv2.morphologyEx(aligned,cv2.MORPH_CLOSE,
        np.ones((1,11),np.uint8)),cv2.MORPH_OPEN,np.ones((1,max(1,int(w*.16))),np.uint8))
    vertical=cv2.morphologyEx(cv2.morphologyEx(aligned,cv2.MORPH_CLOSE,
        np.ones((5,1),np.uint8)),cv2.MORPH_OPEN,np.ones((max(1,int(h*.10)),1),np.uint8))
    ys=bands(np.count_nonzero(horizontal,axis=1),w*.44)
    result={'status':'abstained','deskew_degrees':angle,'matrix':matrix.tolist(),
            'image_size':[w,h],'rows':[],'column_boundaries':[],'row_boundaries':ys,
            'reason':None}
    if len(ys)<8 or abs(angle)>=1.49:
        result['reason']='insufficient_horizontal_evidence_or_skew_at_limit';return result
    proj=np.count_nonzero(vertical[ys[0]:ys[-1]+1],axis=0)
    span=ys[-1]-ys[0]
    xs=[]; supports=[]
    for prior in expected_columns:
        lo=max(0,int((prior-.022)*w));hi=min(w,int((prior+.022)*w)+1)
        x=lo+int(np.argmax(proj[lo:hi]))
        support=float(proj[x]/span)
        if support<.18:
            result['reason']='missing_column_line_evidence';return result
        xs.append(x);supports.append(round(support,4))
    if any(b-a<.025*w for a,b in zip(xs,xs[1:])):
        result['reason']='overlapping_column_windows';return result
    # Reject horizontal text baselines: a genuine row boundary must have
    # independent line evidence in the serial/code area and the strength area.
    local_h=cv2.morphologyEx(cv2.morphologyEx(aligned,cv2.MORPH_CLOSE,
        np.ones((1,3),np.uint8)),cv2.MORPH_OPEN,np.ones((1,max(1,int(w*.075))),np.uint8))
    left=np.count_nonzero(local_h[:,xs[0]:xs[2]],axis=1)/(xs[2]-xs[0])
    right=np.count_nonzero(local_h[:,xs[4]:xs[5]],axis=1)/(xs[5]-xs[4])
    # Allow small residual perspective / scan skew across the width.
    left=cv2.dilate(left.astype('float32').reshape(-1,1),np.ones((7,1),np.uint8)).ravel()
    right=cv2.dilate(right.astype('float32').reshape(-1,1),np.ones((7,1),np.uint8)).ravel()
    support=np.minimum(left,right)
    ys=bands(support,.55)
    result['row_boundaries']=ys
    if len(ys)<8:
        result['reason']='insufficient_cross_column_row_boundaries';return result
    result.update(status='unverified_grid_candidate',column_boundaries=xs,
                  column_support=supports)
    # Each cell remains review-only. Weak borders are recorded, not inferred as merges.
    def h_support(y,l,r):
        return float(np.count_nonzero(np.any(horizontal[max(0,y-5):min(h,y+6),l:r]>0,axis=0))/max(1,r-l))
    def v_support(x,t,b):
        return float(np.count_nonzero(np.any(vertical[t:b,max(0,x-5):min(w,x+6)]>0,axis=1))/max(1,b-t))
    inverse=cv2.invertAffineTransform(matrix)
    for i,(t,b) in enumerate(zip(ys,ys[1:])):
        cells=[]
        for j,(l,r) in enumerate(zip(xs,xs[1:])):
            edges=[h_support(t,l,r),h_support(b,l,r),v_support(l,t,b),v_support(r,t,b)]
            poly=np.array([[l,t],[r,t],[r,b],[l,b]],dtype=np.float64)
            original=poly@inverse[:,:2].T+inverse[:,2]
            polygon=[[round(float(x/w),8),round(float(y/h),8)] for x,y in original]
            valid=all(0<=x<=1 and 0<=y<=1 for x,y in polygon)
            bbox=[min(x for x,y in polygon),min(y for x,y in polygon),max(x for x,y in polygon),max(y for x,y in polygon)]
            strong=valid and min(edges)>=.65 and b-t>=12 and r-l>=18
            cells.append({'row':i,'col':j,'aligned_box_px':[l,t,r,b],
                          'source_polygon':polygon,'bbox':bbox,'edge_support':[round(x,4) for x in edges],
                          'status':'four_edge_candidate' if strong else 'weak_geometry',
                          'relationship_status':'unverified','retrieval_eligible':False})
        result['rows'].append({'row':i,'cells':cells})
    return result
